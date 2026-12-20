"""Tests for the core sync reconciliation logic."""

from __future__ import annotations

import configparser
import os
import stat
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from steam_game_watcher import sync as sync_mod

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _setup_common(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    config = SimpleNamespace()
    games_dir = tmp_path / "Games"

    recorded: dict[str, Any] = {
        "db_written": None,
        "dirty_calls": [],
        "launch_opts_calls": [],
    }

    def fake_write_db(names: set[str]) -> None:
        recorded["db_written"] = names

    def fake_set_dirty(value: bool = True) -> None:
        recorded["dirty_calls"].append(value)

    def fake_set_defaults(cfg: Any) -> None:
        recorded["launch_opts_calls"].append(cfg)

    monkeypatch.setattr(sync_mod, "get_games_dir", lambda cfg: games_dir)
    monkeypatch.setattr(sync_mod, "read_game_overrides", lambda cfg: {})
    monkeypatch.setattr(sync_mod, "write_db", fake_write_db)
    monkeypatch.setattr(sync_mod, "set_dirty", fake_set_dirty)
    monkeypatch.setattr(sync_mod, "set_default_launch_options", fake_set_defaults)
    monkeypatch.setattr(sync_mod, "resolve_icon", lambda *a, **k: "steam")
    monkeypatch.setattr(sync_mod, "get_non_steam_games", lambda cfg: {})
    monkeypatch.setattr(sync_mod, "get_installed_games", lambda cfg: {})
    monkeypatch.setattr(sync_mod, "read_db", lambda: set())
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [])
    monkeypatch.setattr("steam_game_watcher.config.load_config", lambda: config)

    return recorded


def _make_steam_game(lib: Path, appid: str, name: str) -> dict[str, str]:
    (lib / "steamapps" / "common" / name).mkdir(parents=True, exist_ok=True)
    (lib / "steamapps" / "compatdata" / appid).mkdir(parents=True, exist_ok=True)
    return {
        "appid": appid,
        "installdir": name,
        "library": str(lib),
        "state_flags": "4",
    }


def test_sync_creates_links_and_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    game_info = _make_steam_game(lib, "10", "GameA")
    monkeypatch.setattr(
        sync_mod, "get_installed_games", lambda cfg: {"GameA": game_info}
    )
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])

    sync_mod.sync()

    games_dir = tmp_path / "Games"
    dest = games_dir / "GameA"
    assert dest.is_dir()

    install_link = dest / "install-dir"
    assert install_link.is_symlink()
    assert install_link.resolve() == (lib / "steamapps" / "common" / "GameA").resolve()

    compat_link = dest / "compat-data"
    assert compat_link.is_symlink()
    assert compat_link.resolve() == (lib / "steamapps" / "compatdata" / "10").resolve()

    desktop = dest / "launcher.desktop"
    content = desktop.read_text()
    assert "[Desktop Entry]" in content
    assert "Name=GameA" in content
    assert "Exec=steam steam://rungameid/10" in content
    assert "Icon=steam" in content
    assert "StartupWMClass=steam_app_10" in content
    mode = stat.S_IMODE(os.stat(desktop).st_mode)
    assert mode == 0o755

    directory = dest / ".directory"
    assert directory.read_text() == "[Desktop Entry]\nIcon=steam\n"

    assert recorded["db_written"] == {"GameA"}
    assert recorded["dirty_calls"] == [True]
    assert len(recorded["launch_opts_calls"]) == 1


def test_sync_updates_existing_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    game_info = _make_steam_game(lib, "10", "GameA")
    monkeypatch.setattr(
        sync_mod, "get_installed_games", lambda cfg: {"GameA": game_info}
    )
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])

    dest = tmp_path / "Games" / "GameA"
    dest.mkdir(parents=True)
    old_target = tmp_path / "old-place"
    old_target.mkdir()
    (dest / "install-dir").symlink_to(old_target)

    sync_mod.sync()

    assert (dest / "install-dir").resolve() == (
        lib / "steamapps" / "common" / "GameA"
    ).resolve()


def test_sync_uses_install_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    game_info = _make_steam_game(lib, "10", "GameA")
    override_dir = tmp_path / "custom-install"
    override_dir.mkdir()
    monkeypatch.setattr(
        sync_mod, "get_installed_games", lambda cfg: {"GameA": game_info}
    )
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])
    monkeypatch.setattr(
        sync_mod,
        "read_game_overrides",
        lambda cfg: {"GameA": {"install_path": str(override_dir)}},
    )

    sync_mod.sync()

    link = tmp_path / "Games" / "GameA" / "install-dir"
    assert link.is_symlink()
    assert link.resolve() == override_dir.resolve()


def test_sync_removes_managed_only_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    games_dir = tmp_path / "Games"
    old_dir = games_dir / "OldGame"
    old_dir.mkdir(parents=True)
    (old_dir / "install-dir").write_text("stale")
    (old_dir / "launcher.desktop").write_text("stale")
    (old_dir / ".directory").write_text("stale")
    monkeypatch.setattr(sync_mod, "read_db", lambda: {"OldGame"})

    sync_mod.sync()

    assert not old_dir.exists()
    assert recorded["db_written"] == set()
    assert recorded["dirty_calls"] == [True]


def test_sync_preserves_user_files_in_removed_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_common(tmp_path, monkeypatch)
    games_dir = tmp_path / "Games"
    old_dir = games_dir / "OldGame"
    old_dir.mkdir(parents=True)
    (old_dir / "install-dir").write_text("stale")
    (old_dir / "launcher.desktop").write_text("stale")
    (old_dir / ".directory").write_text("stale")
    (old_dir / "save-backup.txt").write_text("keep me")
    monkeypatch.setattr(sync_mod, "read_db", lambda: {"OldGame"})

    sync_mod.sync()

    assert old_dir.is_dir()
    assert not (old_dir / "install-dir").exists()
    assert not (old_dir / "launcher.desktop").exists()
    assert not (old_dir / ".directory").exists()
    assert (old_dir / "save-backup.txt").read_text() == "keep me"


def test_sync_non_steam_game(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    install_dir = tmp_path / "GOG Games" / "My Game"
    install_dir.mkdir(parents=True)
    exe = install_dir / "game.exe"
    exe.write_text("")

    non_steam = {
        "ns:My Game": {
            "appid": "1234",
            "name": "My Game",
            "exe": str(exe),
            "start_dir": str(install_dir),
            "launch_options": "",
            "is_non_steam": True,
        }
    }
    monkeypatch.setattr(sync_mod, "get_non_steam_games", lambda cfg: non_steam)

    sync_mod.sync()

    dest = tmp_path / "Games" / "My Game"
    assert dest.is_dir()
    link = dest / "install-dir"
    assert link.is_symlink()
    assert link.resolve() == install_dir.resolve()
    assert not (dest / "compat-data").exists()
    content = (dest / "launcher.desktop").read_text()
    assert "Name=My Game" in content
    assert "Exec=steam steam://rungameid/1234" in content
    assert (dest / ".directory").read_text() == "[Desktop Entry]\nIcon=steam\n"
    assert recorded["db_written"] == {"ns:My Game"}


def test_sync_no_changes_does_not_mark_dirty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    game_info = _make_steam_game(lib, "10", "GameA")
    monkeypatch.setattr(
        sync_mod, "get_installed_games", lambda cfg: {"GameA": game_info}
    )
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])
    monkeypatch.setattr(sync_mod, "read_db", lambda: {"GameA"})

    sync_mod.sync()

    assert recorded["dirty_calls"] == []
    assert recorded["db_written"] == {"GameA"}


def test_resolve_non_steam_install_dir_existing_dir(tmp_path: Path) -> None:
    game_dir = tmp_path / "game"
    game_dir.mkdir()
    exe = game_dir / "game.exe"
    exe.write_text("")

    assert sync_mod.resolve_non_steam_install_dir(str(exe), "") == game_dir
    assert sync_mod.resolve_non_steam_install_dir("", str(game_dir)) == game_dir


def test_resolve_non_steam_install_dir_unresolvable() -> None:
    assert sync_mod.resolve_non_steam_install_dir("relative.exe", "") is None


def test_symlink_helpers_handle_existing_and_files(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"

    sync_mod.make_symlink(target, link)
    assert link.is_symlink()
    assert link.resolve() == target.resolve()

    sync_mod.make_symlink(target, link)
    assert link.is_symlink()

    target2 = tmp_path / "target2"
    target2.mkdir()
    sync_mod.make_symlink(target2, link)
    assert link.resolve() == target2.resolve()

    sync_mod.remove_symlink(link)
    assert not link.is_symlink()

    regular_file = tmp_path / "regular-file"
    regular_file.write_text("data")
    sync_mod.remove_symlink(regular_file)
    assert not regular_file.exists()

    sync_mod.remove_symlink(tmp_path / "missing")


def test_resolve_non_steam_install_dir_relative_exe(
    tmp_path: Path,
) -> None:
    start_dir = tmp_path / "game"
    start_dir.mkdir()

    assert sync_mod.resolve_non_steam_install_dir("game.exe", str(start_dir)) == (
        start_dir
    )
    assert (
        sync_mod.resolve_non_steam_install_dir(r"C:\Games\game.exe", str(start_dir))
        == start_dir
    )


def test_sync_removes_links_for_missing_steam_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    info = {
        "appid": "10",
        "installdir": "GameA",
        "library": str(lib),
        "state_flags": "4",
    }
    monkeypatch.setattr(sync_mod, "get_installed_games", lambda cfg: {"GameA": info})
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])

    games_dir = tmp_path / "Games"
    dest = games_dir / "GameA"
    dest.mkdir(parents=True)
    stale = tmp_path / "stale"
    stale.mkdir()
    (dest / "install-dir").symlink_to(stale)
    (dest / "compat-data").symlink_to(stale)

    sync_mod.sync()

    assert not (dest / "install-dir").is_symlink()
    assert not (dest / "compat-data").is_symlink()


def test_sync_non_steam_missing_install_warnings_and_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    compat = lib / "steamapps" / "compatdata" / "200"
    compat.mkdir(parents=True)
    non_steam = {
        "ns:NoOverride": {
            "appid": "100",
            "name": "NoOverride",
            "exe": "relative.exe",
            "start_dir": "",
            "launch_options": "",
            "is_non_steam": True,
        },
        "ns:Override": {
            "appid": "200",
            "name": "Override",
            "exe": "relative.exe",
            "start_dir": "",
            "launch_options": "",
            "is_non_steam": True,
        },
    }
    monkeypatch.setattr(sync_mod, "get_non_steam_games", lambda cfg: non_steam)
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])
    monkeypatch.setattr(
        sync_mod,
        "read_game_overrides",
        lambda cfg: {"Override": {"install_path": str(tmp_path / "missing")}},
    )
    logs: list[str] = []
    monkeypatch.setattr(sync_mod, "log", logs.append)

    sync_mod.sync()

    no_override = tmp_path / "Games" / "NoOverride"
    override = tmp_path / "Games" / "Override"
    assert not (no_override / "install-dir").is_symlink()
    assert not (no_override / "compat-data").is_symlink()
    assert not (override / "install-dir").is_symlink()
    compat_link = override / "compat-data"
    assert compat_link.is_symlink()
    assert compat_link.resolve() == compat.resolve()
    assert any("could not resolve install dir" in line for line in logs)
    assert any("install_path for 'Override' does not exist" in line for line in logs)


def test_sync_skips_missing_cleanup_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    monkeypatch.setattr(sync_mod, "read_db", lambda: {"Ghost"})

    sync_mod.sync()

    assert recorded["db_written"] == set()


def test_sync_blacklists_runtime_tools_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    lib = tmp_path / "Steam"
    games = {
        "GameA": _make_steam_game(lib, "10", "GameA"),
        "Proton - Experimental": _make_steam_game(
            lib, "1493710", "Proton - Experimental"
        ),
        "SteamLinuxRuntime_sniper": _make_steam_game(
            lib, "1628350", "SteamLinuxRuntime_sniper"
        ),
        "Steamworks Shared": _make_steam_game(lib, "228980", "Steamworks Shared"),
    }
    monkeypatch.setattr(sync_mod, "get_installed_games", lambda cfg: games)
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda cfg: [str(lib)])

    sync_mod.sync()

    games_dir = tmp_path / "Games"
    assert (games_dir / "GameA").is_dir()
    assert not (games_dir / "Proton - Experimental").exists()
    assert not (games_dir / "SteamLinuxRuntime_sniper").exists()
    assert not (games_dir / "Steamworks Shared").exists()
    assert recorded["db_written"] == {"GameA"}


def test_sync_blacklist_can_be_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _setup_common(tmp_path, monkeypatch)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("blacklist")
    cfg.set("blacklist", "enabled", "false")
    monkeypatch.setattr("steam_game_watcher.config.load_config", lambda: cfg)
    lib = tmp_path / "Steam"
    games = {
        "GameA": _make_steam_game(lib, "10", "GameA"),
        "Proton - Experimental": _make_steam_game(
            lib, "1493710", "Proton - Experimental"
        ),
    }
    monkeypatch.setattr(sync_mod, "get_installed_games", lambda c: games)
    monkeypatch.setattr(sync_mod, "get_steam_libraries", lambda c: [str(lib)])

    sync_mod.sync()

    assert (tmp_path / "Games" / "Proton - Experimental").is_dir()
    assert recorded["db_written"] == {"GameA", "Proton - Experimental"}
