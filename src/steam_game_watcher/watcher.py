"""Run inotifywait and sync when files change."""

from __future__ import annotations

import os
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

from steam_game_watcher.config import (
    get_games_dir,
    get_library_vdf,
    get_steam_dir,
    load_config,
)
from steam_game_watcher.launch_options import get_dirty
from steam_game_watcher.steam import (
    find_shortcuts_files,
    get_steam_libraries,
    log,
)
from steam_game_watcher.sync import sync


def drain(proc: subprocess.Popen[str]) -> None:
    """Drain any buffered inotify events (1-second debounce)."""
    stdout = proc.stdout
    assert stdout is not None
    while True:
        ready, _, _ = select.select([stdout], [], [], 1.0)
        if not ready:
            break
        stdout.readline()


def cmd_watch() -> None:
    config = load_config()
    games_dir = get_games_dir(config)
    steam_dir = get_steam_dir(config)
    library_vdf = get_library_vdf(config)

    games_dir.mkdir(parents=True, exist_ok=True)

    if not shutil.which("inotifywait"):
        log("Error: inotifywait not found — install 'inotify-tools'")
        sys.exit(1)

    if not steam_dir.is_dir():
        log(f"Error: Steam directory not found at {steam_dir}")
        sys.exit(1)

    sync()

    watch_dirs: list[str] = []
    libs = get_steam_libraries(config)

    for lib in libs:
        common = Path(lib) / "steamapps" / "common"
        compat = Path(lib) / "steamapps" / "compatdata"
        if common.is_dir():
            watch_dirs.append(str(common))
        compat.mkdir(parents=True, exist_ok=True)
        watch_dirs.append(str(compat))

    watch_dirs.append(str(library_vdf))
    watch_dirs.append(str(steam_dir))

    for sf in find_shortcuts_files(config):
        watch_dirs.append(str(sf))

    total = len(libs) * 2 + 2 + len(find_shortcuts_files(config))
    log(f"Watching {len(libs)} libraries ({total} watches)")

    proc = subprocess.Popen(
        [
            "inotifywait",
            "-m",
            "-e",
            "create",
            "-e",
            "delete",
            "-e",
            "move",
            "-e",
            "modify",
            "-e",
            "close_write",
            "--format",
            "%e|%w%f",
            *watch_dirs,
        ],
        stdout=subprocess.PIPE,
        text=True,
    )

    try:
        stdout = proc.stdout
        assert stdout is not None
        for line in stdout:
            line = line.strip()
            if not line:
                continue

            parts = line.split("|", 1)
            flags = parts[0] if len(parts) > 0 else ""
            path = parts[1] if len(parts) > 1 else ""

            if path.endswith("steam.pid") and "delete" in flags.lower():
                drain(proc)
                log("Steam closed — waiting for cleanup…")
                time.sleep(5)
                if get_dirty():
                    log("Syncing (games changed since last launch-options sync)…")
                    sync()
                else:
                    log("Steam closed — no changes since last sync, skipping")
                continue

            if path.endswith("libraryfolders.vdf"):
                drain(proc)
                log("libraryfolders.vdf changed, restarting watcher…")
                proc.terminate()
                os.execv(sys.executable, [sys.executable, *sys.argv])

            if path.endswith("shortcuts.vdf"):
                drain(proc)
                log("shortcuts.vdf changed, syncing…")
                sync()
                continue

            drain(proc)
            log("Change detected, syncing…")
            sync()
    finally:
        proc.terminate()
