"""Tests for default launch option application."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from steam_game_watcher import launch_options as lo_mod
from steam_game_watcher.launch_options import (
    get_dirty,
    set_default_launch_options,
    set_dirty,
)
from steam_game_watcher.vdf import get_app_launch_options, parse_vdf

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _reset_dirty() -> Iterator[None]:
    set_dirty(True)
    yield
    set_dirty(True)


def test_dirty_flag_roundtrip() -> None:
    set_dirty(False)
    assert get_dirty() is False

    set_dirty(True)
    assert get_dirty() is True

    set_dirty()
    assert get_dirty() is True


def test_skips_when_not_dirty(monkeypatch: pytest.MonkeyPatch) -> None:
    set_dirty(False)
    logs: list[str] = []
    steam_checks: list[object] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(
        lo_mod, "is_steam_running", lambda cfg: steam_checks.append(cfg)
    )

    set_default_launch_options(object())

    assert steam_checks == []
    assert any("already up to date" in line for line in logs)
    assert get_dirty() is False


def test_skips_when_steam_running(monkeypatch: pytest.MonkeyPatch) -> None:
    logs: list[str] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(lo_mod, "is_steam_running", lambda cfg: True)

    set_default_launch_options(object())

    assert any("Steam is running" in line for line in logs)
    assert get_dirty() is True


def test_skips_without_localconfig(monkeypatch: pytest.MonkeyPatch) -> None:
    logs: list[str] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(lo_mod, "is_steam_running", lambda cfg: False)
    monkeypatch.setattr(lo_mod, "find_localconfig_files", lambda cfg: [])

    set_default_launch_options(object())

    assert any("No localconfig.vdf found" in line for line in logs)
    assert get_dirty() is False


def test_sets_default_options_on_missing_games(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_file = tmp_path / "localconfig.vdf"
    cfg_file.write_text(
        '"UserLocalConfigStore"\n'
        "{\n"
        '\t"Software"\n'
        "\t{\n"
        '\t\t"Valve"\n'
        "\t\t{\n"
        '\t\t\t"Steam"\n'
        "\t\t\t{\n"
        '\t\t\t\t"apps"\n'
        "\t\t\t\t{\n"
        '\t\t\t\t\t"10"\n'
        "\t\t\t\t\t{\n"
        '\t\t\t\t\t\t"LaunchOptions"\t\t"keep-me"\n'
        "\t\t\t\t\t}\n"
        '\t\t\t\t\t"30"\n'
        "\t\t\t\t\t{\n"
        '\t\t\t\t\t\t"LaunchOptions"\t\t"   "\n'
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    logs: list[str] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(lo_mod, "is_steam_running", lambda cfg: False)
    monkeypatch.setattr(lo_mod, "find_localconfig_files", lambda cfg: [cfg_file])
    monkeypatch.setattr(
        lo_mod, "get_default_launch_options", lambda cfg: "gamemoderun %command%"
    )
    monkeypatch.setattr(
        lo_mod,
        "get_installed_games",
        lambda cfg: {
            "GameA": {"appid": "10"},
            "GameB": {"appid": "20"},
        },
    )
    monkeypatch.setattr(
        lo_mod,
        "get_non_steam_games",
        lambda cfg: {
            "ns:NonSteam": {"appid": "30"},
        },
    )

    set_default_launch_options(object())

    root = parse_vdf(cfg_file.read_text())["UserLocalConfigStore"]
    assert get_app_launch_options(root, "10") == "keep-me"
    assert get_app_launch_options(root, "20") == "gamemoderun %command%"
    assert get_app_launch_options(root, "30") == "gamemoderun %command%"
    assert get_dirty() is False
    assert any("Set default launch options on 2 games" in line for line in logs)
    assert any("Launch options synced" in line for line in logs)


def test_continues_after_read_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_path = tmp_path / "directory-instead-of-file"
    bad_path.mkdir()
    logs: list[str] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(lo_mod, "is_steam_running", lambda cfg: False)
    monkeypatch.setattr(lo_mod, "find_localconfig_files", lambda cfg: [bad_path])
    monkeypatch.setattr(lo_mod, "get_default_launch_options", lambda cfg: "%command%")
    monkeypatch.setattr(lo_mod, "get_installed_games", lambda cfg: {})
    monkeypatch.setattr(lo_mod, "get_non_steam_games", lambda cfg: {})

    set_default_launch_options(object())

    assert any("Could not read" in line for line in logs)
    assert get_dirty() is False


def test_existing_options_prevent_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_file = tmp_path / "localconfig.vdf"
    cfg_file.write_text(
        '"UserLocalConfigStore"\n'
        "{\n"
        '\t"Software"\n'
        "\t{\n"
        '\t\t"Valve"\n'
        "\t\t{\n"
        '\t\t\t"Steam"\n'
        "\t\t\t{\n"
        '\t\t\t\t"apps"\n'
        "\t\t\t\t{\n"
        '\t\t\t\t\t"10"\n'
        "\t\t\t\t\t{\n"
        '\t\t\t\t\t\t"LaunchOptions"\t\t"existing"\n'
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    logs: list[str] = []
    writes: list[object] = []
    monkeypatch.setattr(lo_mod, "log", logs.append)
    monkeypatch.setattr(lo_mod, "is_steam_running", lambda cfg: False)
    monkeypatch.setattr(lo_mod, "find_localconfig_files", lambda cfg: [cfg_file])
    monkeypatch.setattr(lo_mod, "get_default_launch_options", lambda cfg: "%command%")
    monkeypatch.setattr(
        lo_mod,
        "get_installed_games",
        lambda cfg: {"GameA": {"appid": "10"}},
    )
    monkeypatch.setattr(lo_mod, "get_non_steam_games", lambda cfg: {})
    monkeypatch.setattr(lo_mod, "write_vdf", lambda path, root: writes.append(path))

    set_default_launch_options(object())

    assert writes == []
    assert get_dirty() is False
    assert any("Launch options synced" in line for line in logs)
