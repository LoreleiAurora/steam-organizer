"""Tests for the inotify watcher loop."""

from __future__ import annotations

import io
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock

import pytest

from steam_game_watcher import watcher as watcher_mod

if TYPE_CHECKING:
    from pathlib import Path


def _setup_watch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    libs: list[Path] | None = None,
    shortcuts: list[Path] | None = None,
) -> SimpleNamespace:
    steam_dir = tmp_path / "Steam"
    steam_dir.mkdir(exist_ok=True)
    games_dir = tmp_path / "Games"
    library_vdf = steam_dir / "steamapps" / "libraryfolders.vdf"
    synced: list[bool] = []
    logs: list[str] = []
    cfg = object()

    monkeypatch.setattr(watcher_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(watcher_mod, "get_games_dir", lambda c: games_dir)
    monkeypatch.setattr(watcher_mod, "get_steam_dir", lambda c: steam_dir)
    monkeypatch.setattr(watcher_mod, "get_library_vdf", lambda c: library_vdf)
    monkeypatch.setattr(watcher_mod, "get_steam_libraries", lambda c: libs or [])
    monkeypatch.setattr(watcher_mod, "find_shortcuts_files", lambda c: shortcuts or [])
    monkeypatch.setattr(watcher_mod, "sync", lambda: synced.append(True))
    monkeypatch.setattr(watcher_mod, "log", logs.append)
    return SimpleNamespace(
        steam_dir=steam_dir,
        games_dir=games_dir,
        library_vdf=library_vdf,
        synced=synced,
        logs=logs,
    )


def test_drain_reads_ready_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    stdout = io.StringIO("first\nsecond\n")
    proc = SimpleNamespace(stdout=stdout)
    timeouts: list[float] = []

    def fake_select(
        read: list[object], write: list[object], error: list[object], timeout: float
    ) -> tuple[list[object], list[object], list[object]]:
        timeouts.append(timeout)
        if len(timeouts) == 1:
            return [stdout], [], []
        return [], [], []

    monkeypatch.setattr(watcher_mod.select, "select", fake_select)

    watcher_mod.drain(proc)  # type: ignore[arg-type]

    assert timeouts == [1.0, 1.0]
    assert stdout.readline() == "second\n"


def test_cmd_watch_missing_inotifywait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _setup_watch(tmp_path, monkeypatch)
    monkeypatch.setattr(watcher_mod.shutil, "which", lambda name: None)

    with pytest.raises(SystemExit) as exc:
        watcher_mod.cmd_watch()

    assert exc.value.code == 1
    assert env.games_dir.is_dir()
    assert any("inotifywait not found" in line for line in env.logs)
    assert env.synced == []


def test_cmd_watch_missing_steam_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _setup_watch(tmp_path, monkeypatch)
    env.steam_dir.rmdir()
    monkeypatch.setattr(
        watcher_mod.shutil, "which", lambda name: "/usr/bin/inotifywait"
    )

    with pytest.raises(SystemExit) as exc:
        watcher_mod.cmd_watch()

    assert exc.value.code == 1
    assert any("Steam directory not found" in line for line in env.logs)
    assert env.synced == []


def test_cmd_watch_restarts_on_libraryfolders_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lib = tmp_path / "Library"
    (lib / "steamapps" / "common").mkdir(parents=True)
    shortcut = tmp_path / "shortcuts.vdf"
    env = _setup_watch(tmp_path, monkeypatch, libs=[lib], shortcuts=[shortcut])
    monkeypatch.setattr(
        watcher_mod.shutil, "which", lambda name: "/usr/bin/inotifywait"
    )

    proc = SimpleNamespace(
        stdout=io.StringIO("MODIFY|/events/libraryfolders.vdf\n"),
        terminate=Mock(),
    )
    popen_calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_popen(args: list[str], **kwargs: Any) -> SimpleNamespace:
        popen_calls.append((args, kwargs))
        return proc

    drain_calls: list[object] = []
    exec_calls: list[tuple[str, list[str]]] = []

    def fake_execv(path: str, args: list[str]) -> None:
        exec_calls.append((path, args))
        raise SystemExit(99)

    monkeypatch.setattr(watcher_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(watcher_mod, "drain", lambda p: drain_calls.append(p))
    monkeypatch.setattr(watcher_mod.os, "execv", fake_execv)
    monkeypatch.setattr(watcher_mod.sys, "argv", ["steam-game-watcher"])

    with pytest.raises(SystemExit) as exc:
        watcher_mod.cmd_watch()

    assert exc.value.code == 99
    assert len(env.synced) == 1
    assert len(drain_calls) == 1
    assert exec_calls == [
        (sys.executable, [sys.executable, "steam-game-watcher"]),
    ]
    assert proc.terminate.call_count == 2
    assert any("restarting watcher" in line for line in env.logs)
    assert popen_calls
    args, kwargs = popen_calls[0]
    assert args[0] == "inotifywait"
    assert str(lib / "steamapps" / "common") in args
    assert str(lib / "steamapps" / "compatdata") in args
    assert str(env.library_vdf) in args
    assert str(env.steam_dir) in args
    assert str(shortcut) in args
    assert kwargs["text"] is True


def test_cmd_watch_processes_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lib = tmp_path / "Library"
    lib.mkdir()
    env = _setup_watch(tmp_path, monkeypatch, libs=[lib])
    monkeypatch.setattr(
        watcher_mod.shutil, "which", lambda name: "/usr/bin/inotifywait"
    )

    lines = (
        "\n"
        "DELETE|/events/steam.pid\n"
        "DELETE|/events/steam.pid\n"
        "CREATE|/events/shortcuts.vdf\n"
        "CLOSE_WRITE|/events/random.txt\n"
        "PLAIN\n"
    )
    proc = SimpleNamespace(stdout=io.StringIO(lines), terminate=Mock())

    def fake_popen(args: list[str], **kwargs: object) -> SimpleNamespace:
        return proc

    dirty_values = iter([True, False])
    sleeps: list[float] = []
    drains: list[object] = []
    monkeypatch.setattr(watcher_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        watcher_mod.time, "sleep", lambda seconds: sleeps.append(seconds)
    )
    monkeypatch.setattr(watcher_mod, "get_dirty", lambda: next(dirty_values))
    monkeypatch.setattr(watcher_mod, "drain", lambda p: drains.append(p))

    watcher_mod.cmd_watch()

    assert len(env.synced) == 5
    assert sleeps == [5, 5]
    assert len(drains) == 5
    proc.terminate.assert_called_once()
    assert any("waiting for cleanup" in line for line in env.logs)
    assert any("no changes since last sync" in line for line in env.logs)
    assert any("shortcuts.vdf changed" in line for line in env.logs)
    assert any("Change detected" in line for line in env.logs)
    assert (lib / "steamapps" / "compatdata").is_dir()
