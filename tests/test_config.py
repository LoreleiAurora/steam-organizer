"""Tests for configuration loading, overrides, database, and detection."""

from __future__ import annotations

import configparser
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from steam_game_watcher import config as config_mod
from steam_game_watcher.config import (
    detect_default_launch_options,
    get_blacklist_enabled,
    get_blacklist_patterns,
    get_default_launch_options,
    get_games_dir,
    get_icon_override,
    get_icons_dir,
    get_install_override,
    get_librarycache,
    get_steam_dir,
    is_blacklisted,
    load_config,
    read_db,
    read_game_overrides,
    save_config,
    write_db,
)

if TYPE_CHECKING:
    import pytest


def _make_config(steam_dir: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("paths")
    cfg.set("paths", "steam_dir", str(steam_dir))
    cfg.set("paths", "games_dir", str(steam_dir / "Games"))
    cfg.set("paths", "icons_dir", str(steam_dir / "icons"))
    cfg.add_section("launch")
    cfg.set("launch", "default_launch_options", "%command%")
    return cfg


def test_load_config_creates_default_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    monkeypatch.setattr(config_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", config_dir / "config.ini")
    monkeypatch.setattr(config_mod, "DB_FILE", config_dir / "managed.list")

    cfg = load_config()

    assert (config_dir / "config.ini").is_file()
    assert cfg.has_section("paths")
    assert cfg.has_section("launch")
    assert cfg.has_section("blacklist")
    assert cfg.get("paths", "games_dir").endswith("/Games")
    assert get_default_launch_options(cfg).endswith("%command%")
    assert get_blacklist_enabled(cfg) is True


def test_load_config_reads_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    cfg_file = config_dir / "config.ini"
    cfg_file.write_text(
        "[paths]\ngames_dir = /tmp/my-games\n"
        "[launch]\ndefault_launch_options = gamemoderun %command%\n"
    )
    monkeypatch.setattr(config_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_file)
    monkeypatch.setattr(config_mod, "DB_FILE", config_dir / "managed.list")

    cfg = load_config()

    assert get_games_dir(cfg) == Path("/tmp/my-games")
    assert get_default_launch_options(cfg) == "gamemoderun %command%"
    # missing path keys are filled from defaults
    assert cfg.has_option("paths", "steam_dir")


def test_save_config_creates_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "nested" / "cfg"
    monkeypatch.setattr(config_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", config_dir / "config.ini")

    cfg = _make_config(tmp_path)
    save_config(cfg)

    assert (config_dir / "config.ini").is_file()


def test_read_write_db_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    monkeypatch.setattr(config_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_mod, "DB_FILE", config_dir / "managed.list")

    assert read_db() == set()

    write_db({"Zelda", "Hollow Knight", "ns:My Game"})

    assert read_db() == {"Zelda", "Hollow Knight", "ns:My Game"}


def test_read_db_ignores_blank_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    db_file = config_dir / "managed.list"
    db_file.write_text("\nGameA\n\nGameB\n\n")
    monkeypatch.setattr(config_mod, "DB_FILE", db_file)

    assert read_db() == {"GameA", "GameB"}


def test_read_game_overrides(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    cfg.add_section("game: Hollow Knight")
    cfg.set("game: Hollow Knight", "install_path", "/games/hk")
    cfg.set("game: Hollow Knight", "icon", "hk-icon")
    cfg.add_section("game: ")
    cfg.set("game: ", "icon", "ignored")
    cfg.add_section("other")
    cfg.set("other", "icon", "ignored")

    overrides = read_game_overrides(cfg)

    assert overrides == {
        "Hollow Knight": {"install_path": "/games/hk", "icon": "hk-icon"}
    }


def test_get_install_override(tmp_path: Path) -> None:
    existing = tmp_path / "install"
    existing.mkdir()
    overrides = {
        "GameA": {"install_path": str(existing)},
        "GameB": {"install_path": str(tmp_path / "missing")},
        "GameC": {"install_path": ""},
    }

    assert get_install_override("GameA", overrides) == existing
    assert get_install_override("GameB", overrides) is None
    assert get_install_override("GameC", overrides) is None
    assert get_install_override("Unknown", overrides) is None


def test_get_icon_override() -> None:
    overrides = {
        "GameA": {"icon": "custom"},
        "GameB": {"icon": "   "},
        "GameC": {},
    }

    assert get_icon_override("GameA", overrides) == "custom"
    assert get_icon_override("GameB", overrides) is None
    assert get_icon_override("GameC", overrides) is None
    assert get_icon_override("Unknown", overrides) is None


def test_detect_default_launch_options_with_compat_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steam_dir = tmp_path / "Steam"
    (steam_dir / "compatibilitytools.d" / "PROTON-CACHYOS").mkdir(parents=True)
    cfg = _make_config(steam_dir)

    def fake_which(name: str) -> str | None:
        if name == "game-performance":
            return "/usr/bin/game-performance"
        return None

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise AssertionError("pacman should not be called")

    monkeypatch.setattr(config_mod.shutil, "which", fake_which)
    monkeypatch.setattr(config_mod.subprocess, "run", fake_run)

    result = detect_default_launch_options(cfg)

    assert result == "PROTON_ENABLE_WAYLAND=1 game-performance %command%"


def test_detect_default_launch_options_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steam_dir = tmp_path / "Steam"
    steam_dir.mkdir()
    cfg = _make_config(steam_dir)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            args=["pacman", "-Q", "proton-cachyos"], returncode=1, stdout=b""
        )

    monkeypatch.setattr(config_mod.shutil, "which", lambda name: None)
    monkeypatch.setattr(config_mod.subprocess, "run", fake_run)

    assert detect_default_launch_options(cfg) == "%command%"


def test_detect_default_launch_options_pacman_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steam_dir = tmp_path / "Steam"
    steam_dir.mkdir()
    cfg = _make_config(steam_dir)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(
            args=["pacman", "-Q", "proton-cachyos"], returncode=0, stdout=b""
        )

    def fake_which(name: str) -> str | None:
        return "/usr/bin/tool" if name == "mangohud" else None

    monkeypatch.setattr(config_mod.shutil, "which", fake_which)
    monkeypatch.setattr(config_mod.subprocess, "run", fake_run)

    assert (
        detect_default_launch_options(cfg)
        == "PROTON_ENABLE_WAYLAND=1 mangohud %command%"
    )


def test_get_steam_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("paths")
    cfg.set("paths", "steam_dir", "~/SteamTest")

    assert get_steam_dir(cfg) == Path.home() / "SteamTest"


def test_constants() -> None:
    assert "install-dir" in config_mod.MANAGED_FILES
    assert ".directory" in config_mod.MANAGED_FILES
    assert config_mod.NS_PREFIX == "ns:"


def test_load_config_fills_missing_sections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    cfg_file = config_dir / "config.ini"
    cfg_file.write_text("[other]\nfoo = bar\n")
    monkeypatch.setattr(config_mod, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_file)
    monkeypatch.setattr(config_mod, "DB_FILE", config_dir / "managed.list")

    cfg = load_config()

    assert cfg.has_section("paths")
    assert cfg.get("paths", "games_dir") == str(Path.home() / "Games")
    assert cfg.has_section("launch")
    assert get_default_launch_options(cfg) == "%command%"
    saved = configparser.ConfigParser(interpolation=None)
    saved.optionxform = lambda option: option  # type: ignore[method-assign]
    saved.read(cfg_file)
    assert saved.has_option("paths", "steam_dir")
    assert saved.get("launch", "default_launch_options") == "%command%"


def test_blacklist_helpers(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path / "Steam")
    cfg.add_section("blacklist")
    cfg.set("blacklist", "enabled", "true")
    cfg.set("blacklist", "patterns", "Proton*, SteamLinuxRuntime*, Custom Game")

    assert get_blacklist_enabled(cfg) is True
    assert get_blacklist_patterns(cfg) == [
        "Proton*",
        "SteamLinuxRuntime*",
        "Custom Game",
    ]
    assert is_blacklisted("Proton - Experimental", cfg) is True
    assert is_blacklisted("SteamLinuxRuntime_sniper", cfg) is True
    assert is_blacklisted("Custom Game", cfg) is True
    assert is_blacklisted("Stardew Valley", cfg) is False

    cfg.set("blacklist", "enabled", "false")
    assert get_blacklist_enabled(cfg) is False
    assert is_blacklisted("Proton - Experimental", cfg) is False


def test_blacklist_defaults_when_section_missing(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path / "Steam")

    assert get_blacklist_enabled(cfg) is True
    assert is_blacklisted("Proton 9.0", cfg) is True
    assert is_blacklisted("SteamLinuxRuntime", cfg) is True
    assert is_blacklisted("Steamworks Shared", cfg) is True
    assert is_blacklisted("Hollow Knight", cfg) is False


def test_icons_and_librarycache_paths(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path / "Steam")
    cfg.set("paths", "icons_dir", "~/icons")

    assert get_icons_dir(cfg) == Path.home() / "icons"
    assert get_librarycache(cfg) == (tmp_path / "Steam" / "appcache" / "librarycache")


def test_detect_ignores_compat_files_and_falls_back_to_pacman(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steam_dir = tmp_path / "Steam"
    compat_tools = steam_dir / "compatibilitytools.d"
    compat_tools.mkdir(parents=True)
    (compat_tools / "not-a-tool").write_text("")
    cfg = _make_config(steam_dir)

    def fake_which(name: str) -> str | None:
        return "/usr/bin/gamemoderun" if name == "gamemoderun" else None

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError

    monkeypatch.setattr(config_mod.shutil, "which", fake_which)
    monkeypatch.setattr(config_mod.subprocess, "run", fake_run)

    assert detect_default_launch_options(cfg) == "gamemoderun %command%"
