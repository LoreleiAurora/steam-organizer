"""Find Steam libraries, installed games, and non-Steam shortcuts."""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path
from typing import Any

from steam_game_watcher.config import (
    NS_PREFIX,
    get_library_vdf,
    get_steam_dir,
    get_steam_userdata,
)
from steam_game_watcher.vdf import parse_binary_vdf


def log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"{ts} - {msg}", flush=True)


def get_steam_libraries(config: Any) -> list[str]:
    """Return all Steam library roots, including the default one."""
    steam_dir = get_steam_dir(config)
    library_vdf = get_library_vdf(config)

    libs: list[str] = [str(steam_dir)]
    if library_vdf.is_file():
        text = library_vdf.read_text()
        for m in re.finditer(r'"path"\s+"([^"]*)"', text):
            p = m.group(1).replace("\\\\", "\\")
            if Path(p).is_dir():
                libs.append(p)

    seen: set[str] = set()
    result: list[str] = []
    for lib in libs:
        if lib not in seen:
            seen.add(lib)
            result.append(lib)
    return result


def parse_manifest(path: Path) -> dict[str, str]:
    """Parse a text VDF appmanifest_*.acf file."""
    text = path.read_text()
    fields: dict[str, str] = {}
    for key in ("appid", "installdir", "StateFlags"):
        m = re.search(rf'"{key}"\s+"([^"]*)"', text)
        if m:
            fields[key] = m.group(1)
    return fields


def get_installed_games(config: Any) -> dict[str, dict[str, str]]:
    """Return {installdir: {appid, installdir, library, state_flags}}.

    If the same installdir exists in multiple libraries (transient
    state during a Steam "move"), prefer the one with StateFlags "4".
    """
    games: dict[str, dict[str, str]] = {}
    for lib in get_steam_libraries(config):
        steamapps = Path(lib) / "steamapps"
        for manifest in steamapps.glob("appmanifest_*.acf"):
            if not manifest.is_file():
                continue
            fields = parse_manifest(manifest)
            appid = fields.get("appid", "")
            installdir = fields.get("installdir", "")
            state_flags = fields.get("StateFlags", "")
            if not appid or not installdir:
                continue
            entry: dict[str, str] = {
                "appid": appid,
                "installdir": installdir,
                "library": lib,
                "state_flags": state_flags,
            }
            existing = games.get(installdir)
            if existing is None:
                games[installdir] = entry
            else:
                new_prio = 2 if state_flags == "4" else 1
                old_prio = 2 if existing["state_flags"] == "4" else 1
                if new_prio >= old_prio:
                    games[installdir] = entry
    return games


def find_shortcuts_files(config: Any) -> list[Path]:
    """Find all shortcuts.vdf files (one per Steam user)."""
    files: list[Path] = []
    userdata = get_steam_userdata(config)
    if not userdata.is_dir():
        return files
    for user_dir in userdata.iterdir():
        cfg = user_dir / "config" / "shortcuts.vdf"
        if cfg.is_file():
            files.append(cfg)
    return files


def get_non_steam_games(config: Any) -> dict[str, dict[str, Any]]:
    """Return {prefixed_name: {appid, name, exe, start_dir, ...}}."""
    games: dict[str, dict[str, Any]] = {}
    for path in find_shortcuts_files(config):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if not data:
            continue
        root = parse_binary_vdf(data)
        shortcuts = root.get("shortcuts", {})
        if not isinstance(shortcuts, dict):
            continue
        for _key, entry in shortcuts.items():
            if not isinstance(entry, dict):
                continue
            app_name = entry.get("AppName", entry.get("appname", ""))
            if not app_name:
                continue
            appid_raw = entry.get("appid", 0)
            if isinstance(appid_raw, str):
                appid_raw = int(appid_raw)
            appid = str(appid_raw & 0xFFFFFFFF)
            exe = entry.get("Exe", entry.get("exe", ""))
            if isinstance(exe, str):
                exe = exe.strip('"')
            start_dir = entry.get("StartDir", entry.get("startdir", ""))
            if isinstance(start_dir, str):
                start_dir = start_dir.strip('"')
            if not start_dir and exe:
                start_dir = str(Path(exe).parent)
            launch_opts = entry.get("LaunchOptions", entry.get("launchoptions", ""))
            db_name = f"{NS_PREFIX}{app_name}"
            games[db_name] = {
                "appid": appid,
                "name": app_name,
                "exe": exe,
                "start_dir": start_dir,
                "launch_options": launch_opts if launch_opts else "",
                "is_non_steam": True,
            }
    return games


def is_steam_running(config: Any) -> bool:
    try:
        result = subprocess.run(
            ["pgrep", "-x", "steam"],
            capture_output=True,
        )
        return result.returncode == 0
    except FileNotFoundError:
        try:
            result = subprocess.run(
                ["pidof", "steam"],
                capture_output=True,
            )
            return result.returncode == 0
        except FileNotFoundError:
            return False


def find_localconfig_files(config: Any) -> list[Path]:
    files: list[Path] = []
    userdata = get_steam_userdata(config)
    if not userdata.is_dir():
        return files
    for user_dir in userdata.iterdir():
        cfg = user_dir / "config" / "localconfig.vdf"
        if cfg.is_file():
            files.append(cfg)
    return files
