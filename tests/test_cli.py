"""Tests for CLI dispatch and module entry point."""

from __future__ import annotations

import runpy
import sys

import pytest

from steam_game_watcher import cli


def test_main_dispatches_all_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []

    for name in (
        "cmd_watch",
        "cmd_sync",
        "cmd_list",
        "cmd_set_defaults",
        "cmd_games",
        "cmd_config",
        "cmd_detect",
        "cmd_doctor",
    ):

        def record(name: str = name) -> None:
            called.append(name)

        monkeypatch.setattr(cli, name, record)

    cases = [
        ([], "cmd_watch"),
        (["watch"], "cmd_watch"),
        ([""], "cmd_watch"),
        (["sync"], "cmd_sync"),
        (["list"], "cmd_list"),
        (["set-defaults"], "cmd_set_defaults"),
        (["games"], "cmd_games"),
        (["config"], "cmd_config"),
        (["detect"], "cmd_detect"),
        (["doctor"], "cmd_doctor"),
    ]
    for args, expected in cases:
        called.clear()
        monkeypatch.setattr(sys, "argv", ["steam-game-watcher", *args])
        cli.main()
        assert called == [expected]


def test_main_help_flags(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for flag in ("help", "-h", "--help"):
        monkeypatch.setattr(sys, "argv", ["steam-game-watcher", flag])
        cli.main()
        out = capsys.readouterr().out
        assert "Usage: steam-game-watcher <command>" in out


def test_main_unknown_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["steam-game-watcher", "bogus"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "Unknown command: bogus" in captured.err
    assert "Usage: steam-game-watcher <command>" in captured.err


def test_main_module_entrypoint(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[bool] = []
    monkeypatch.setattr(cli, "main", lambda: called.append(True))

    runpy.run_module("steam_game_watcher.__main__", run_name="__main__")

    assert called == [True]
