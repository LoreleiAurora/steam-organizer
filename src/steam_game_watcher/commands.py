"""Implement the commands behind the CLI."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

from steam_game_watcher.config import (
    BLACKLIST_SECTION,
    CONFIG_FILE,
    GAME_SECTION_PREFIX,
    detect_default_launch_options,
    get_default_launch_options,
    get_games_dir,
    get_steam_dir,
    load_config,
    read_db,
    read_game_overrides,
    save_config,
)
from steam_game_watcher.launch_options import set_default_launch_options, set_dirty
from steam_game_watcher.steam import (
    find_localconfig_files,
    find_shortcuts_files,
    is_steam_running,
)
from steam_game_watcher.sync import sync


def cmd_sync() -> None:
    get_games_dir(load_config()).mkdir(parents=True, exist_ok=True)
    sync()


def cmd_list() -> None:
    config = load_config()
    games_dir = get_games_dir(config)
    game_overrides = read_game_overrides(config)
    db = read_db()

    print(f"Games directory: {games_dir}")
    if not db:
        print("No games tracked.")
        return

    print(f"\nTracked games ({len(db)}):")
    for game in sorted(db):
        if game.startswith("ns:"):
            name = game[3:]
            tag = "non-Steam"
        else:
            name = game
            tag = "Steam"
        dest = games_dir / name
        status = "✓" if dest.is_dir() else "✗ (missing)"
        markers = []
        if name in game_overrides:
            fields = game_overrides[name]
            if "install_path" in fields:
                markers.append("override")
            if "icon" in fields:
                markers.append(f"icon={fields['icon']}")
        marker_str = f" ({', '.join(markers)})" if markers else ""
        print(f"  {status}  [{tag}]  {name}{marker_str}")


def cmd_set_defaults() -> None:
    config = load_config()
    if is_steam_running(config):
        print("Steam is running. Close it first to safely modify launch options.")
        sys.exit(1)
    set_dirty(True)
    set_default_launch_options(config)


def cmd_config() -> None:
    config = load_config()

    if len(sys.argv) < 3:
        print(f"Config file: {CONFIG_FILE}\n")
        print("[paths]")
        for key in config.options("paths"):
            print(f"  {key} = {config.get('paths', key)}")
        print("\n[launch]")
        for key in config.options("launch"):
            print(f"  {key} = {config.get('launch', key)}")
        if config.has_section(BLACKLIST_SECTION):
            print(f"\n[{BLACKLIST_SECTION}]")
            for key in config.options(BLACKLIST_SECTION):
                print(f"  {key} = {config.get(BLACKLIST_SECTION, key)}")
        return

    section, _, key = sys.argv[2].partition(".")

    if section == "paths" and len(sys.argv) >= 4:
        val = sys.argv[3]
        if key in ("games_dir", "steam_dir", "icons_dir"):
            config.set("paths", key, str(Path(val).expanduser()))
            save_config(config)
            print(f"Set {key} = {Path(val).expanduser()}")
        else:
            print(f"Unknown path key: {key}")
            sys.exit(1)
    elif section == "launch" and len(sys.argv) >= 4:
        if key == "default_launch_options":
            val = " ".join(sys.argv[3:])
            config.set("launch", key, val)
            save_config(config)
            print(f"Set {key} = {val}")
            print("Run 'steam-game-watcher set-defaults' (with Steam closed) to apply.")
        else:
            print(f"Unknown launch key: {key}")
            sys.exit(1)
    elif section == BLACKLIST_SECTION and len(sys.argv) >= 4:
        if key in ("enabled", "patterns"):
            val = " ".join(sys.argv[3:])
            config.set(BLACKLIST_SECTION, key, val)
            save_config(config)
            print(f"Set {key} = {val}")
        else:
            print(f"Unknown blacklist key: {key}")
            sys.exit(1)
    else:
        print("Usage: steam-game-watcher config [section.key] [value]")
        sys.exit(1)


def cmd_detect() -> None:
    config = load_config()
    detected = detect_default_launch_options(config)
    current = get_default_launch_options(config)

    print(f"Current config:  {current}")
    print(f"Detected:        {detected}")

    if detected == current:
        print("\nConfig is already up to date.")
        return

    if len(sys.argv) >= 3 and sys.argv[2] == "--force":
        config.set("launch", "default_launch_options", detected)
        save_config(config)
        print(f"\nUpdated config to: {detected}")
        print("Run 'steam-game-watcher set-defaults' (with Steam closed) to apply.")
    else:
        print("\nTo update, run: steam-game-watcher detect --force")


def cmd_games() -> None:
    config = load_config()

    if len(sys.argv) < 3:
        game_overrides = read_game_overrides(config)
        if not game_overrides:
            print("No game overrides set.")
            return
        print("Game overrides:")
        for name in sorted(game_overrides):
            fields = game_overrides[name]
            parts = []
            if "install_path" in fields:
                parts.append(f"install={fields['install_path']}")
            if "icon" in fields:
                parts.append(f"icon={fields['icon']}")
            print(f"  {name}  ({', '.join(parts)})")
        return

    action = sys.argv[2]

    def ensure_section(name: str) -> str:
        section = f"{GAME_SECTION_PREFIX}{name}"
        if not config.has_section(section):
            config.add_section(section)
        return section

    if action == "set-install" and len(sys.argv) >= 5:
        name = sys.argv[3]
        path = Path(sys.argv[4]).expanduser()
        if not path.is_dir():
            print(f"Error: path does not exist: {path}")
            sys.exit(1)
        section = ensure_section(name)
        config.set(section, "install_path", str(path))
        save_config(config)
        print(f"Set install_path: {name} → {path}")
    elif action == "set-icon" and len(sys.argv) >= 5:
        name = sys.argv[3]
        icon_val = sys.argv[4]
        section = ensure_section(name)
        config.set(section, "icon", icon_val)
        save_config(config)
        print(f"Set icon: {name} → {icon_val}")
    elif action == "show" and len(sys.argv) >= 4:
        name = sys.argv[3]
        section = f"{GAME_SECTION_PREFIX}{name}"
        if not config.has_section(section):
            print(f"No override found for '{name}'")
            sys.exit(1)
        print(f"[{section}]")
        for key in config.options(section):
            print(f"  {key} = {config.get(section, key)}")
    elif action == "remove" and len(sys.argv) >= 4:
        name = sys.argv[3]
        field = sys.argv[4] if len(sys.argv) >= 5 else None
        section = f"{GAME_SECTION_PREFIX}{name}"
        if not config.has_section(section):
            print(f"No override found for '{name}'")
            sys.exit(1)
        if field:
            if config.has_option(section, field):
                config.remove_option(section, field)
                if not config.options(section):
                    config.remove_section(section)
                save_config(config)
                print(f"Removed {field} for '{name}'")
            else:
                print(f"Field '{field}' not set for '{name}'")
                sys.exit(1)
        else:
            config.remove_section(section)
            save_config(config)
            print(f"Removed all overrides for '{name}'")
    elif action == "list":
        game_overrides = read_game_overrides(config)
        if not game_overrides:
            print("No game overrides set.")
        else:
            print("Game overrides:")
            for name in sorted(game_overrides):
                fields = game_overrides[name]
                parts = []
                if "install_path" in fields:
                    parts.append(f"install={fields['install_path']}")
                if "icon" in fields:
                    parts.append(f"icon={fields['icon']}")
                print(f"  {name}  ({', '.join(parts)})")
    else:
        print(
            "Usage: steam-game-watcher games "
            "[list|show|set-install|set-icon|remove] [name] [value]"
        )
        sys.exit(1)


def cmd_doctor() -> None:
    print("Running diagnostics…\n")
    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []

    config = load_config()
    steam_dir = get_steam_dir(config)
    games_dir = get_games_dir(config)
    game_overrides = read_game_overrides(config)

    def header(title: str) -> None:
        print("━" * 50)
        print(title)
        print("━" * 50)

    # check dependencies
    header("Dependencies")
    if not shutil.which("inotifywait"):
        errors.append("inotifywait not found — install 'inotify-tools'")
        print("  ✗ inotifywait (REQUIRED)")
    else:
        print("  ✓ inotifywait")

    if importlib.util.find_spec("PIL") is not None:
        print("  ✓ Pillow (icon conversion)")
    else:
        warnings.append(
            "Pillow not installed — JPEG/WebP icon conversion unavailable "
            "(pip install '.[icons]')"
        )
        print("  ! Pillow not installed (optional)")

    if shutil.which("convert"):
        print("  ✓ ImageMagick convert (icon conversion fallback)")
    else:
        info.append("ImageMagick 'convert' not found — optional icon fallback")
        print("  · ImageMagick convert not found (optional)")

    # check paths
    header("Paths")
    if CONFIG_FILE.is_file():
        print(f"  ✓ config file: {CONFIG_FILE}")
    else:
        warnings.append("Config file missing — will be created on next run")
        print(f"  ! config file missing: {CONFIG_FILE}")

    if steam_dir.is_dir():
        print(f"  ✓ Steam directory: {steam_dir}")
    else:
        errors.append(f"Steam directory not found: {steam_dir}")
        print(f"  ✗ Steam directory missing: {steam_dir}")

    library_vdf = steam_dir / "steamapps" / "libraryfolders.vdf"
    if library_vdf.is_file():
        print(f"  ✓ libraryfolders.vdf: {library_vdf}")
    else:
        warnings.append("libraryfolders.vdf not found — only default library used")
        print("  ! libraryfolders.vdf not found")

    manifests = list((steam_dir / "steamapps").glob("appmanifest_*.acf"))
    if manifests:
        print(f"  ✓ {len(manifests)} installed game manifest(s) in default library")
    else:
        info.append("No appmanifest_*.acf found in default library")
        print("  · no installed game manifests in default library")

    if games_dir.is_dir():
        if os.access(games_dir, os.W_OK):
            print(f"  ✓ games directory writable: {games_dir}")
        else:
            errors.append(f"Games directory not writable: {games_dir}")
            print(f"  ✗ games directory not writable: {games_dir}")
    elif games_dir.parent.is_dir() and os.access(games_dir.parent, os.W_OK):
        print(f"  · games directory will be created: {games_dir}")
    else:
        errors.append(f"Cannot create Games directory: {games_dir}")
        print(f"  ✗ games directory parent not writable: {games_dir.parent}")

    # Steam user data and running state
    header("Steam user data")
    shortcuts_files = find_shortcuts_files(config)
    if shortcuts_files:
        print(f"  ✓ {len(shortcuts_files)} shortcuts.vdf file(s)")
    else:
        warnings.append(
            "No shortcuts.vdf found — non-Steam games will not be discovered"
        )
        print("  ! no shortcuts.vdf found")

    localconfig_files = find_localconfig_files(config)
    if localconfig_files:
        print(f"  ✓ {len(localconfig_files)} localconfig.vdf file(s)")
    else:
        warnings.append("No localconfig.vdf found — launch options cannot be applied")
        print("  ! no localconfig.vdf found")

    if is_steam_running(config):
        warnings.append("Steam is running — launch options apply after Steam closes")
        print("  ! Steam is running")
    else:
        print("  ✓ Steam not running")

    # tracked games
    header("Tracked games")
    db = read_db()
    print(f"  {len(db)} tracked game(s), {len(game_overrides)} override(s)")
    missing = [
        g for g in sorted(db) if not (games_dir / g.removeprefix("ns:")).is_dir()
    ]
    if missing:
        warnings.append(f"{len(missing)} tracked game folder(s) missing in {games_dir}")
        for g in missing:
            print(f"  ! missing folder: {g}")
    elif db:
        print("  ✓ all tracked game folders present")

    # final summary
    print()
    if info:
        print(f"· {len(info)} info")
        for i in info:
            print(f"  • {i}")
    if warnings:
        print(f"\n! {len(warnings)} warning(s)")
        for w in warnings:
            print(f"  • {w}")
    if errors:
        print(f"\n✗ {len(errors)} error(s)")
        for e in errors:
            print(f"  • {e}")
    if not errors and not warnings:
        print("✓ All checks passed")

    sys.exit(1 if errors else 0)
