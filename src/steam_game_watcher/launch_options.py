"""Fill in default launch options for games that don't have any."""

from __future__ import annotations

from typing import Any

from steam_game_watcher.config import (
    get_default_launch_options,
    is_blacklisted,
)
from steam_game_watcher.steam import (
    find_localconfig_files,
    get_installed_games,
    get_non_steam_games,
    is_steam_running,
    log,
)
from steam_game_watcher.vdf import (
    ensure_app_entry,
    get_app_launch_options,
    parse_vdf,
    write_vdf,
)

# Module-level flag: True when game set changed since last launch-options sync.
_launch_options_dirty: bool = True


def get_dirty() -> bool:
    return _launch_options_dirty


def set_dirty(value: bool = True) -> None:
    global _launch_options_dirty
    _launch_options_dirty = value


def set_default_launch_options(config: Any) -> None:
    """Set default launch options on games that have none set.

    Only runs when Steam is not running AND the game set has
    changed since the last application.
    """
    if not _launch_options_dirty:
        log("Launch options already up to date — skipping")
        return

    if is_steam_running(config):
        log("Steam is running — skipping launch options (will apply on close)")
        return

    config_files = find_localconfig_files(config)
    if not config_files:
        log("No localconfig.vdf found — skipping launch options")
        set_dirty(False)
        return

    default_opts = get_default_launch_options(config)

    installed = get_installed_games(config)
    non_steam = get_non_steam_games(config)
    appids: set[str] = set()
    for name, info in installed.items():
        if not is_blacklisted(name, config):
            appids.add(info["appid"])
    for name, info in non_steam.items():
        if not is_blacklisted(name.removeprefix("ns:"), config):
            appids.add(info["appid"])

    for cfg_path in config_files:
        try:
            text = cfg_path.read_text()
        except OSError as e:
            log(f"Could not read {cfg_path}: {e}")
            continue

        parsed = parse_vdf(text)
        root = parsed.get("UserLocalConfigStore", parsed)

        modified = False
        set_count = 0

        for appid in appids:
            existing = get_app_launch_options(root, appid)
            if existing is not None and existing.strip() != "":
                continue
            app_dict = ensure_app_entry(root, appid)
            app_dict["LaunchOptions"] = default_opts
            modified = True
            set_count += 1

        if modified:
            write_vdf(cfg_path, root)
            log(f"Set default launch options on {set_count} games in {cfg_path.name}")

    set_dirty(False)
    log("Launch options synced — will skip until next change")
