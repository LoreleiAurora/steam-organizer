"""Tests for icon format detection, conversion, and resolution."""

from __future__ import annotations

import configparser
import subprocess
import sys
import types
from pathlib import Path

import pytest

from steam_game_watcher import icons as icons_mod
from steam_game_watcher.icons import (
    detect_image_format,
    find_hicolor_icon,
    find_librarycache_icon,
    install_icon_to_hicolor,
    resolve_icon,
    try_imagemagick_convert,
    try_pillow_convert,
)


def _make_config(tmp_path: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("paths")
    cfg.set("paths", "steam_dir", str(tmp_path / "Steam"))
    cfg.set("paths", "icons_dir", str(tmp_path / "icons"))
    cfg.set("paths", "games_dir", str(tmp_path / "Games"))
    return cfg


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"\xff\xd8\xff\xe0rest", "jpeg"),
        (b"\x89PNG\r\n\x1a\nrest", "png"),
        (b"\x00\x00\x01\x00rest", "ico"),
        (b"RIFF\x00\x00\x00\x00WEBP", "webp"),
        (b"GIF89a", None),
    ],
)
def test_detect_image_format(tmp_path: Path, data: bytes, expected: str | None) -> None:
    path = tmp_path / "image.bin"
    path.write_bytes(data)
    assert detect_image_format(path) == expected


def test_detect_image_format_missing(tmp_path: Path) -> None:
    assert detect_image_format(tmp_path / "missing.png") is None


def test_try_pillow_convert_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.jpg"
    dest = tmp_path / "dest.png"
    calls: list[tuple[object, ...]] = []

    class FakeImage:
        LANCZOS = object()

        @staticmethod
        def open(path: object) -> FakeImage:
            calls.append(("open", path))
            return FakeImage()

        def convert(self, mode: str) -> FakeImage:
            calls.append(("convert", mode))
            return self

        def thumbnail(self, size: tuple[int, int], resample: object) -> None:
            calls.append(("thumbnail", size, resample))

        def save(self, path: object, fmt: str) -> None:
            calls.append(("save", path, fmt))
            Path(path).write_bytes(b"converted")

    fake_pil = types.ModuleType("PIL")
    fake_pil.Image = FakeImage  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PIL", fake_pil)

    assert try_pillow_convert(source, dest, 128) is True
    assert dest.read_bytes() == b"converted"
    assert ("open", source) in calls
    assert ("convert", "RGBA") in calls
    assert ("save", dest, "PNG") in calls


def test_try_pillow_convert_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FailingImage:
        @staticmethod
        def open(path: object) -> object:
            raise RuntimeError("bad image")

    fake_pil = types.ModuleType("PIL")
    fake_pil.Image = FailingImage  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PIL", fake_pil)

    assert try_pillow_convert(tmp_path / "in.jpg", tmp_path / "out.png") is False


def test_try_imagemagick_convert_missing_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(icons_mod.shutil, "which", lambda name: None)
    assert try_imagemagick_convert(tmp_path / "in.jpg", tmp_path / "out.png") is False


def test_try_imagemagick_convert_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "in.jpg"
    dest = tmp_path / "out.png"
    commands: list[list[str]] = []

    def fake_run(args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        assert isinstance(args, list)
        commands.append(args)
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=b"")

    monkeypatch.setattr(icons_mod.shutil, "which", lambda name: "/usr/bin/convert")
    monkeypatch.setattr(icons_mod.subprocess, "run", fake_run)

    assert try_imagemagick_convert(source, dest, 64) is True
    assert commands
    assert commands[0][0] == "convert"
    assert "64x64>" in commands[0]
    assert commands[0][-1] == str(dest)


def test_try_imagemagick_convert_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(args: object, **kwargs: object) -> object:
        raise subprocess.CalledProcessError(1, ["convert"])

    monkeypatch.setattr(icons_mod.shutil, "which", lambda name: "/usr/bin/convert")
    monkeypatch.setattr(icons_mod.subprocess, "run", fake_run)

    assert try_imagemagick_convert(tmp_path / "in.jpg", tmp_path / "out.png") is False


def test_install_icon_to_hicolor_copies_png(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    source = tmp_path / "source.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\ncontent")

    result = install_icon_to_hicolor(cfg, source, "10", size=128)

    assert result == tmp_path / "icons" / "128x128" / "apps" / "steam_icon_10.png"
    assert result is not None
    assert result.read_bytes() == source.read_bytes()


def test_install_icon_to_hicolor_uses_pillow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    source = tmp_path / "source.jpg"
    source.write_bytes(b"\xff\xd8data")
    calls: list[tuple[Path, Path, int]] = []

    def fake_pillow(src: Path, dest: Path, size: int) -> bool:
        calls.append((src, dest, size))
        dest.write_bytes(b"pillow")
        return True

    monkeypatch.setattr(icons_mod, "try_pillow_convert", fake_pillow)

    result = install_icon_to_hicolor(cfg, source, "11", size=64)

    assert result == tmp_path / "icons" / "64x64" / "apps" / "steam_icon_11.png"
    assert calls and calls[0][0] == source and calls[0][2] == 64


def test_install_icon_to_hicolor_uses_imagemagick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    source = tmp_path / "source.jpg"
    source.write_bytes(b"\xff\xd8data")

    monkeypatch.setattr(icons_mod, "try_pillow_convert", lambda src, dest, size: False)

    def fake_imagemagick(src: Path, dest: Path, size: int) -> bool:
        dest.write_bytes(b"magick")
        return True

    monkeypatch.setattr(icons_mod, "try_imagemagick_convert", fake_imagemagick)

    result = install_icon_to_hicolor(cfg, source, "12")

    assert result is not None
    assert result.read_bytes() == b"magick"


def test_install_icon_to_hicolor_returns_none_when_conversion_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    source = tmp_path / "source.jpg"
    source.write_bytes(b"\xff\xd8data")
    monkeypatch.setattr(icons_mod, "try_pillow_convert", lambda src, dest, size: False)
    monkeypatch.setattr(
        icons_mod, "try_imagemagick_convert", lambda src, dest, size: False
    )

    assert install_icon_to_hicolor(cfg, source, "13") is None


def test_find_hicolor_icon(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    assert find_hicolor_icon(cfg, "42") is None

    icons_dir = tmp_path / "icons"
    (icons_dir / "256x256" / "apps").mkdir(parents=True)
    assert find_hicolor_icon(cfg, "42") is None

    (icons_dir / "256x256" / "apps" / "steam_icon_42.png").write_bytes(b"")
    assert find_hicolor_icon(cfg, "42") == "steam_icon_42"


def test_find_librarycache_icon(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    assert find_librarycache_icon(cfg, "42") is None

    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    librarycache.mkdir(parents=True)
    assert find_librarycache_icon(cfg, "42") is None

    icon = librarycache / "42_icon.ico"
    icon.write_bytes(b"\x00\x00\x01\x00")
    assert find_librarycache_icon(cfg, "42") == icon


def test_find_librarycache_icon_modern_layout(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    app_dir = librarycache / "42"
    app_dir.mkdir(parents=True)
    (app_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\nlogo")
    (app_dir / "header.jpg").write_bytes(b"\xff\xd8header")
    assert find_librarycache_icon(cfg, "42") is None

    icon = app_dir / ("a" * 40 + ".jpg")
    icon.write_bytes(b"\xff\xd8icon")
    assert find_librarycache_icon(cfg, "42") == icon


def test_resolve_icon_override_and_hicolor(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)

    assert (
        resolve_icon(
            cfg,
            "42",
            "GameA",
            {"GameA": {"icon": "custom-icon"}},
        )
        == "custom-icon"
    )

    icons_dir = tmp_path / "icons"
    (icons_dir / "256x256" / "apps").mkdir(parents=True)
    (icons_dir / "256x256" / "apps" / "steam_icon_42.png").write_bytes(b"")
    assert resolve_icon(cfg, "42") == "steam_icon_42"


def test_resolve_icon_installs_librarycache_png(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    librarycache.mkdir(parents=True)
    source = librarycache / "42_icon.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\ncontent")
    logs: list[str] = []
    monkeypatch.setattr(icons_mod, "log", logs.append)

    assert resolve_icon(cfg, "42") == "steam_icon_42"
    assert (tmp_path / "icons" / "256x256" / "apps" / "steam_icon_42.png").is_file()
    assert logs and "Installed icon for appid 42" in logs[0]


def test_resolve_icon_installs_modern_librarycache_icon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    app_dir = librarycache / "42"
    app_dir.mkdir(parents=True)
    source = app_dir / ("a" * 40 + ".jpg")
    source.write_bytes(b"\xff\xd8data")
    logs: list[str] = []
    monkeypatch.setattr(icons_mod, "log", logs.append)

    def fake_pillow(src: Path, dest: Path, size: int) -> bool:
        dest.write_bytes(b"converted")
        return True

    monkeypatch.setattr(icons_mod, "try_pillow_convert", fake_pillow)

    assert resolve_icon(cfg, "42") == "steam_icon_42"
    assert (tmp_path / "icons" / "256x256" / "apps" / "steam_icon_42.png").is_file()
    assert logs and "Installed icon for appid 42" in logs[0]


def test_resolve_icon_returns_unconverted_jpeg_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    librarycache.mkdir(parents=True)
    source = librarycache / "42_icon.jpg"
    source.write_bytes(b"\xff\xd8data")
    monkeypatch.setattr(icons_mod, "try_pillow_convert", lambda src, dest, size: False)
    monkeypatch.setattr(
        icons_mod, "try_imagemagick_convert", lambda src, dest, size: False
    )

    assert resolve_icon(cfg, "42") == str(source)


def test_resolve_icon_falls_back_to_steam(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path)
    librarycache = tmp_path / "Steam" / "appcache" / "librarycache"
    librarycache.mkdir(parents=True)
    (librarycache / "42_icon.ico").write_bytes(b"\x00\x00\x01\x00")
    monkeypatch.setattr(icons_mod, "try_pillow_convert", lambda src, dest, size: False)
    monkeypatch.setattr(
        icons_mod, "try_imagemagick_convert", lambda src, dest, size: False
    )

    assert resolve_icon(cfg, "42") == "steam"
    assert resolve_icon(cfg, "43") == "steam"
