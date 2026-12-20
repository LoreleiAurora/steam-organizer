"""Find, convert, and install game icons."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import TYPE_CHECKING, Any

from steam_game_watcher.config import (
    get_icon_override,
    get_icons_dir,
    get_librarycache,
)
from steam_game_watcher.steam import log

if TYPE_CHECKING:
    from pathlib import Path


def detect_image_format(path: Path) -> str | None:
    try:
        with open(path, "rb") as f:
            header = f.read(16)
    except OSError:
        return None
    if header[:2] == b"\xff\xd8":
        return "jpeg"
    if header[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if header[:4] == b"\x00\x00\x01\x00":
        return "ico"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp"
    return None


def try_pillow_convert(source: Path, dest: Path, size: int = 256) -> bool:
    try:
        from PIL import Image

        img = Image.open(source)
        img = img.convert("RGBA")
        img.thumbnail((size, size), Image.LANCZOS)
        img.save(dest, "PNG")
        return True
    except Exception:
        return False


def try_imagemagick_convert(source: Path, dest: Path, size: int = 256) -> bool:
    if not shutil.which("convert"):
        return False
    try:
        subprocess.run(
            [
                "convert",
                str(source),
                "-resize",
                f"{size}x{size}>",
                "-background",
                "none",
                str(dest),
            ],
            capture_output=True,
            timeout=30,
            check=True,
        )
        return True
    except Exception:
        return False


def install_icon_to_hicolor(
    config: Any,
    source: Path,
    appid: str,
    size: int = 256,
) -> Path | None:
    icons_dir = get_icons_dir(config)
    dest_dir = icons_dir / f"{size}x{size}" / "apps"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"steam_icon_{appid}.png"
    fmt = detect_image_format(source)
    if fmt == "png":
        shutil.copy2(source, dest)
        return dest
    if try_pillow_convert(source, dest, size):
        return dest
    if try_imagemagick_convert(source, dest, size):
        return dest
    return None


def find_hicolor_icon(config: Any, appid: str) -> str | None:
    icons_dir = get_icons_dir(config)
    if not icons_dir.is_dir():
        return None
    for size_dir in icons_dir.iterdir():
        icon = size_dir / "apps" / f"steam_icon_{appid}.png"
        if icon.is_file():
            return f"steam_icon_{appid}"
    return None


def find_librarycache_icon(config: Any, appid: str) -> Path | None:
    librarycache = get_librarycache(config)
    if not librarycache.is_dir():
        return None
    # Legacy Steam layout: <librarycache>/<appid>_icon.<ext>
    for ext in (".jpg", ".png", ".ico", ""):
        candidate = librarycache / f"{appid}_icon{ext}"
        if candidate.is_file():
            return candidate
    # Modern Steam layout: <librarycache>/<appid>/<40-hex-hash>.<ext>
    app_dir = librarycache / appid
    if not app_dir.is_dir():
        return None
    for name in ("icon.png", "icon.jpg", "icon.ico", "icon.webp"):
        candidate = app_dir / name
        if candidate.is_file():
            return candidate
    hashed = sorted(
        entry
        for entry in app_dir.iterdir()
        if entry.is_file()
        and re.fullmatch(r"[0-9a-f]{40}(?:\.[A-Za-z0-9]+)?", entry.name)
        and detect_image_format(entry) is not None
    )
    return hashed[0] if hashed else None


def resolve_icon(
    config: Any,
    appid: str,
    folder_name: str | None = None,
    game_overrides: dict[str, dict[str, str]] | None = None,
) -> str:
    """Resolve the best Icon= value for a .desktop file.

    Priority:
      1. Manual override from [game: ...] icon= field
      2. Already installed in hicolor
      3. Found in librarycache -> convert and install
      4. Librarycache file that can't be converted (JPEG/PNG) -> absolute path
      5. Generic "steam" fallback
    """
    if game_overrides and folder_name:
        icon_override = get_icon_override(folder_name, game_overrides)
        if icon_override:
            return icon_override

    named = find_hicolor_icon(config, appid)
    if named:
        return named

    cache_icon = find_librarycache_icon(config, appid)
    if cache_icon:
        installed = install_icon_to_hicolor(config, cache_icon, appid)
        if installed:
            log(f"Installed icon for appid {appid} from librarycache")
            return f"steam_icon_{appid}"
        fmt = detect_image_format(cache_icon)
        if fmt in ("jpeg", "png"):
            return str(cache_icon)

    return "steam"
