"""Sync ~/Games with what Steam currently has installed."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from steam_game_watcher.config import (
    MANAGED_FILES,
    NS_PREFIX,
    get_games_dir,
    get_install_override,
    is_blacklisted,
    read_db,
    read_game_overrides,
    write_db,
)
from steam_game_watcher.icons import resolve_icon
from steam_game_watcher.launch_options import (
    set_default_launch_options,
    set_dirty,
)
from steam_game_watcher.steam import (
    get_installed_games,
    get_non_steam_games,
    get_steam_libraries,
    log,
)


def make_symlink(target: Path, link: Path) -> None:
    if link.is_symlink():
        if os.readlink(link) == str(target):
            return
        link.unlink()
    link.symlink_to(target)


def remove_symlink(link: Path) -> None:
    if link.is_symlink() or link.is_file():
        link.unlink()


def write_desktop(path: Path, game: str, appid: str, icon: str) -> None:
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={game}",
        "Comment=Play this game on Steam",
        f"Exec=steam steam://rungameid/{appid}",
        f"Icon={icon}",
        "Categories=Game;Steam;",
        "Terminal=false",
        f"StartupWMClass=steam_app_{appid}",
        "",
    ]
    path.write_text("\n".join(lines))
    path.chmod(0o755)


def write_directory_icon(path: Path, icon: str) -> None:
    """Write freedesktop .directory metadata so file managers show game icon."""
    path.write_text(f"[Desktop Entry]\nIcon={icon}\n")


def resolve_install_dir(
    folder_name: str,
    default_path: Path | None,
    game_overrides: dict[str, dict[str, str]],
) -> Path | None:
    override = get_install_override(folder_name, game_overrides)
    if override:
        return override
    return default_path


def resolve_non_steam_install_dir(exe: str, start_dir: str) -> Path | None:
    """Resolve the actual install directory for a non-Steam game."""
    if exe:
        exe_path = Path(exe)
        if not exe_path.is_absolute() or "\\" in exe:
            pass
        elif exe_path.parent.exists():
            return exe_path.parent
        if start_dir:
            combined = Path(start_dir) / exe
            if combined.parent.exists():
                return combined.parent

    if start_dir:
        sd = Path(start_dir)
        if sd.is_absolute() and sd.exists():
            return sd

    return None


def sync() -> None:
    """Full reconciliation of ~/Games/ against current Steam state."""
    from steam_game_watcher.config import load_config

    log("Starting sync…")

    config = load_config()
    games_dir = get_games_dir(config)
    game_overrides = read_game_overrides(config)

    steam_games = {
        name: info
        for name, info in get_installed_games(config).items()
        if not is_blacklisted(name, config)
    }
    non_steam_games = {
        name: info
        for name, info in get_non_steam_games(config).items()
        if not is_blacklisted(name.removeprefix("ns:"), config)
    }
    db = read_db()
    new_db: set[str] = set()

    # Steam games
    for installdir, info in steam_games.items():
        appid = info["appid"]
        lib = info["library"]
        game = installdir
        new_db.add(game)

        dest = games_dir / game
        dest.mkdir(parents=True, exist_ok=True)

        default_install = Path(lib) / "steamapps" / "common" / game
        install_dir = resolve_install_dir(game, default_install, game_overrides)
        install_link = dest / "install-dir"

        if install_dir and install_dir.is_dir():
            make_symlink(install_dir, install_link)
        else:
            remove_symlink(install_link)
            log(f"Warning: install dir for '{game}' not found: {install_dir}")

        compat_path = None
        for cl in get_steam_libraries(config):
            cand = Path(cl) / "steamapps" / "compatdata" / appid
            if cand.is_dir():
                compat_path = cand
                break

        compat_link = dest / "compat-data"
        if compat_path:
            make_symlink(compat_path, compat_link)
        else:
            remove_symlink(compat_link)

        icon = resolve_icon(config, appid, game, game_overrides)
        write_desktop(dest / "launcher.desktop", game, appid, icon)
        write_directory_icon(dest / ".directory", icon)

    # non-Steam games
    for db_name, info in non_steam_games.items():
        appid = info["appid"]
        name = info["name"]
        exe = info["exe"]
        start_dir = info["start_dir"]

        new_db.add(db_name)

        dest = games_dir / name
        dest.mkdir(parents=True, exist_ok=True)

        default_ns_install = resolve_non_steam_install_dir(exe, start_dir)
        install_dir = resolve_install_dir(name, default_ns_install, game_overrides)
        install_link = dest / "install-dir"

        if install_dir and install_dir.is_dir():
            make_symlink(install_dir, install_link)
        else:
            remove_symlink(install_link)
            if name not in game_overrides:
                log(
                    f"Warning: could not resolve install dir for "
                    f"non-Steam game '{name}' "
                    f"(exe={exe!r}, start_dir={start_dir!r})"
                )
            else:
                log(f"Warning: install_path for '{name}' does not exist")

        compat_path = None
        for cl in get_steam_libraries(config):
            cand = Path(cl) / "steamapps" / "compatdata" / appid
            if cand.is_dir():
                compat_path = cand
                break

        compat_link = dest / "compat-data"
        if compat_path:
            make_symlink(compat_path, compat_link)
        else:
            remove_symlink(compat_link)

        icon = resolve_icon(config, appid, name, game_overrides)
        write_desktop(dest / "launcher.desktop", name, appid, icon)
        write_directory_icon(dest / ".directory", icon)

    # clean up removed games
    for game in db:
        if game in new_db:
            continue

        folder_name = game[len(NS_PREFIX) :] if game.startswith(NS_PREFIX) else game

        dest = games_dir / folder_name
        if not dest.is_dir():
            continue

        has_user = any(item.name not in MANAGED_FILES for item in dest.iterdir())

        if has_user:
            for f in MANAGED_FILES:
                p = dest / f
                if p.is_symlink() or p.is_file():
                    p.unlink()
            log(f"Cleaned managed files for '{folder_name}' (user files preserved)")
        else:
            shutil.rmtree(dest)
            log(f"Removed '{folder_name}'")

    if new_db != db:
        set_dirty(True)
        log("Game set changed — launch options will be updated on next Steam close")

    write_db(new_db)
    set_default_launch_options(config)

    log(f"Sync complete. Tracking {len(new_db)} games.")
