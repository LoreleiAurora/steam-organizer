"""Tests for Steam library parsing and non-Steam shortcuts."""

from __future__ import annotations

import configparser
import struct
import subprocess
from typing import TYPE_CHECKING

from steam_game_watcher import steam as steam_mod
from steam_game_watcher.steam import (
    find_localconfig_files,
    find_shortcuts_files,
    get_installed_games,
    get_non_steam_games,
    get_steam_libraries,
    parse_manifest,
)

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _make_config(steam_dir: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("paths")
    cfg.set("paths", "steam_dir", str(steam_dir))
    cfg.set("paths", "games_dir", str(steam_dir.parent / "Games"))
    cfg.set("paths", "icons_dir", str(steam_dir.parent / "icons"))
    cfg.add_section("launch")
    cfg.set("launch", "default_launch_options", "%command%")
    return cfg


def _manifest_text(appid: str, installdir: str, state_flags: str) -> str:
    return (
        '"AppState"\n'
        "{\n"
        f'\t"appid"\t\t"{appid}"\n'
        f'\t"installdir"\t\t"{installdir}"\n'
        f'\t"StateFlags"\t\t"{state_flags}"\n'
        "}\n"
    )


# binary VDF build helpers


def _bstr(value: str) -> bytes:
    return value.encode() + b"\x00"


def _kv_str(key: str, value: str) -> bytes:
    return b"\x01" + _bstr(key) + _bstr(value)


def _kv_int(key: str, value: int) -> bytes:
    return b"\x02" + _bstr(key) + struct.pack("<i", value)


def _map_start(key: str) -> bytes:
    return b"\x00" + _bstr(key)


_END = b"\x08"


def _shortcuts_binary(name: str, exe: str, start_dir: str, appid: int) -> bytes:
    entry = (
        _kv_str("AppName", name)
        + _kv_str("Exe", f'"{exe}"')
        + _kv_str("StartDir", f'"{start_dir}"')
        + _kv_str("LaunchOptions", "")
        + _kv_int("appid", appid)
        + _END
    )
    return _map_start("shortcuts") + _map_start("0") + entry + _END


# tests


def test_parse_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "appmanifest_10.acf"
    manifest.write_text(_manifest_text("10", "GameA", "4"))

    assert parse_manifest(manifest) == {
        "appid": "10",
        "installdir": "GameA",
        "StateFlags": "4",
    }


def test_get_installed_games_single_library(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    steamapps = steam_dir / "steamapps"
    steamapps.mkdir(parents=True)
    (steamapps / "appmanifest_10.acf").write_text(_manifest_text("10", "GameA", "4"))
    (steamapps / "appmanifest_20.acf").write_text(_manifest_text("20", "GameB", "2"))
    (steamapps / "notes.txt").write_text("ignored")

    games = get_installed_games(_make_config(steam_dir))

    assert set(games) == {"GameA", "GameB"}
    assert games["GameA"] == {
        "appid": "10",
        "installdir": "GameA",
        "library": str(steam_dir),
        "state_flags": "4",
    }


def test_get_installed_games_prefers_state_flags_4(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    lib2 = tmp_path / "Library2"
    (steam_dir / "steamapps").mkdir(parents=True)
    (lib2 / "steamapps").mkdir(parents=True)

    (steam_dir / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n'
        '\t"0"\n\t{\n'
        f'\t\t"path"\t\t"{steam_dir}"\n'
        "\t}\n"
        '\t"1"\n\t{\n'
        f'\t\t"path"\t\t"{lib2}"\n'
        "\t}\n"
        "}\n"
    )
    # transitional duplicate: default library has stale StateFlags 2
    (steam_dir / "steamapps" / "appmanifest_10.acf").write_text(
        _manifest_text("10", "GameA", "2")
    )
    (lib2 / "steamapps" / "appmanifest_10.acf").write_text(
        _manifest_text("10", "GameA", "4")
    )

    games = get_installed_games(_make_config(steam_dir))

    assert games["GameA"]["library"] == str(lib2)
    assert games["GameA"]["state_flags"] == "4"


def test_get_steam_libraries_includes_existing_extra_libs(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    lib2 = tmp_path / "Library2"
    lib2.mkdir()
    (steam_dir / "steamapps").mkdir(parents=True)
    (steam_dir / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n'
        '\t"1"\n\t{\n'
        f'\t\t"path"\t\t"{lib2}"\n'
        "\t}\n"
        '\t"2"\n\t{\n'
        '\t\t"path"\t\t"/nonexistent/library"\n'
        "\t}\n"
        "}\n"
    )

    libs = get_steam_libraries(_make_config(steam_dir))

    assert libs == [str(steam_dir), str(lib2)]


def test_get_non_steam_games(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    user_dir = steam_dir / "userdata" / "123" / "config"
    user_dir.mkdir(parents=True)
    (user_dir / "shortcuts.vdf").write_bytes(
        _shortcuts_binary(
            "My Game", "C:/Games/My Game/game.exe", "C:/Games/My Game", 1234
        )
    )

    games = get_non_steam_games(_make_config(steam_dir))

    assert "ns:My Game" in games
    info = games["ns:My Game"]
    assert info["appid"] == "1234"
    assert info["name"] == "My Game"
    assert info["exe"] == "C:/Games/My Game/game.exe"
    assert info["start_dir"] == "C:/Games/My Game"
    assert info["is_non_steam"] is True
    assert info["launch_options"] == ""


def test_get_non_steam_games_empty_shortcuts(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    user_dir = steam_dir / "userdata" / "123" / "config"
    user_dir.mkdir(parents=True)
    (user_dir / "shortcuts.vdf").write_bytes(b"")

    assert get_non_steam_games(_make_config(steam_dir)) == {}


def test_find_shortcuts_and_localconfig(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    cfg_dir = steam_dir / "userdata" / "123" / "config"
    cfg_dir.mkdir(parents=True)
    shortcuts = cfg_dir / "shortcuts.vdf"
    localconfig = cfg_dir / "localconfig.vdf"
    shortcuts.write_bytes(b"")
    localconfig.write_text("")
    cfg = _make_config(steam_dir)

    assert find_shortcuts_files(cfg) == [shortcuts]
    assert find_localconfig_files(cfg) == [localconfig]


def test_find_files_missing_userdata(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path / "Steam")

    assert find_shortcuts_files(cfg) == []
    assert find_localconfig_files(cfg) == []


def test_is_steam_running_true(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args=["pgrep"], returncode=0, stdout=b"1")

    monkeypatch.setattr(steam_mod.subprocess, "run", fake_run)

    assert steam_mod.is_steam_running(object()) is True


def test_is_steam_running_false(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args=["pgrep"], returncode=1, stdout=b"")

    monkeypatch.setattr(steam_mod.subprocess, "run", fake_run)

    assert steam_mod.is_steam_running(object()) is False


def test_get_installed_games_skips_invalid_manifests(tmp_path: Path) -> None:
    steam_dir = tmp_path / "Steam"
    steamapps = steam_dir / "steamapps"
    steamapps.mkdir(parents=True)
    (steamapps / "appmanifest_dir.acf").mkdir()
    (steamapps / "appmanifest_incomplete.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"10"\n}\n'
    )

    assert get_installed_games(_make_config(steam_dir)) == {}


def test_get_non_steam_games_skips_bad_files_and_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing.vdf"
    empty = tmp_path / "empty.vdf"
    empty.write_bytes(b"")
    not_map = tmp_path / "not-map.vdf"
    not_map.write_bytes(_kv_str("shortcuts", "notmap"))
    entries = tmp_path / "entries.vdf"
    valid_entry = (
        _kv_str("AppName", "StrApp")
        + _kv_str("Exe", '"/x/y.exe"')
        + _kv_str("appid", "99")
        + _END
    )
    unnamed_entry = _kv_str("Exe", '"/no/name.exe"') + _END
    entries.write_bytes(
        _map_start("shortcuts")
        + _map_start("0")
        + valid_entry
        + _map_start("1")
        + unnamed_entry
        + _kv_str("2", "notmap")
        + _END
    )
    monkeypatch.setattr(
        steam_mod,
        "find_shortcuts_files",
        lambda cfg: [missing, empty, not_map, entries],
    )

    games = get_non_steam_games(_make_config(tmp_path / "Steam"))

    assert list(games) == ["ns:StrApp"]
    info = games["ns:StrApp"]
    assert info["appid"] == "99"
    assert info["exe"] == "/x/y.exe"
    assert info["start_dir"] == "/x"


def test_is_steam_running_falls_back_to_pidof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(
        args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append(args)
        if args[0] == "pgrep":
            raise FileNotFoundError
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=b"1")

    monkeypatch.setattr(steam_mod.subprocess, "run", fake_run)

    assert steam_mod.is_steam_running(object()) is True
    assert calls == [["pgrep", "-x", "steam"], ["pidof", "steam"]]


def test_is_steam_running_returns_false_when_both_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(args: list[str], **kwargs: object) -> object:
        raise FileNotFoundError

    monkeypatch.setattr(steam_mod.subprocess, "run", fake_run)

    assert steam_mod.is_steam_running(object()) is False
