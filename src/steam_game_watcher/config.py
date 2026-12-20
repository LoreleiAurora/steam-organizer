"""Config loading, path helpers, and default launch option detection."""

from __future__ import annotations

import configparser
import fnmatch
import shutil
import subprocess
from pathlib import Path
from typing import Any

# default config paths and file names

CONFIG_DIR = Path.home() / ".config" / "steam-game-watcher"
CONFIG_FILE = CONFIG_DIR / "config.ini"
DB_FILE = CONFIG_DIR / "managed.list"
MANAGED_FILES = {
    "install-dir",
    "compat-data",
    "launcher.desktop",
    ".directory",
}

NS_PREFIX = "ns:"
GAME_SECTION_PREFIX = "game: "
BLACKLIST_SECTION = "blacklist"
DEFAULT_BLACKLIST_PATTERNS = ("Proton*", "SteamLinuxRuntime*", "Steamworks Shared")


def _default_paths() -> dict[str, str]:
    home = str(Path.home())
    return {
        "games_dir": f"{home}/Games",
        "steam_dir": f"{home}/.local/share/Steam",
        "icons_dir": f"{home}/.local/share/icons/hicolor",
    }


def _default_blacklist() -> dict[str, str]:
    return {
        "enabled": "true",
        "patterns": ", ".join(DEFAULT_BLACKLIST_PATTERNS),
    }


def _new_config() -> configparser.ConfigParser:
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = lambda option: option  # type: ignore[method-assign, assignment]
    return config


def _hardcoded_default_launch_options() -> str:
    return "%command%"


# loading and saving config


def load_config() -> configparser.ConfigParser:
    """Load config.ini, creating it with defaults if it doesn't exist."""
    config = _new_config()

    if not CONFIG_FILE.is_file():
        config = _create_initial_config()
        save_config(config)
    else:
        config.read(CONFIG_FILE)
        changed = False
        if not config.has_section("paths"):
            config.add_section("paths")
            changed = True
        for key, val in _default_paths().items():
            if not config.has_option("paths", key):
                config.set("paths", key, val)
                changed = True
        if not config.has_section("launch"):
            config.add_section("launch")
            changed = True
        if not config.has_option("launch", "default_launch_options"):
            config.set(
                "launch",
                "default_launch_options",
                _hardcoded_default_launch_options(),
            )
            changed = True
        if not config.has_section(BLACKLIST_SECTION):
            config.add_section(BLACKLIST_SECTION)
            changed = True
        for key, val in _default_blacklist().items():
            if not config.has_option(BLACKLIST_SECTION, key):
                config.set(BLACKLIST_SECTION, key, val)
                changed = True
        if changed:
            save_config(config)

    return config


def save_config(config: configparser.ConfigParser) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        config.write(f)


def _create_initial_config() -> configparser.ConfigParser:
    from steam_game_watcher.steam import log  # imported here to avoid circular import

    log("Creating initial config file…")
    config = _new_config()

    config.add_section("paths")
    for key, val in _default_paths().items():
        config.set("paths", key, val)

    config.add_section("launch")
    detected = detect_default_launch_options(config)
    config.set("launch", "default_launch_options", detected)
    log(f"Detected default launch options: {detected}")

    config.add_section(BLACKLIST_SECTION)
    for key, val in _default_blacklist().items():
        config.set(BLACKLIST_SECTION, key, val)

    return config


# path helpers


def get_config_path(config: configparser.ConfigParser, key: str) -> Path:
    raw = config.get("paths", key)
    return Path(raw).expanduser()


def get_steam_dir(config: configparser.ConfigParser) -> Path:
    return get_config_path(config, "steam_dir")


def get_games_dir(config: configparser.ConfigParser) -> Path:
    return get_config_path(config, "games_dir")


def get_icons_dir(config: configparser.ConfigParser) -> Path:
    return get_config_path(config, "icons_dir")


def get_library_vdf(config: configparser.ConfigParser) -> Path:
    return get_steam_dir(config) / "steamapps" / "libraryfolders.vdf"


def get_librarycache(config: configparser.ConfigParser) -> Path:
    return get_steam_dir(config) / "appcache" / "librarycache"


def get_steam_userdata(config: configparser.ConfigParser) -> Path:
    return get_steam_dir(config) / "userdata"


def get_default_launch_options(config: configparser.ConfigParser) -> str:
    return config.get(
        "launch",
        "default_launch_options",
        fallback=_hardcoded_default_launch_options(),
    )


# per-game overrides


def read_game_overrides(
    config: configparser.ConfigParser,
) -> dict[str, dict[str, str]]:
    """Collect [game: ...] sections as {name: {field: value}}."""
    games: dict[str, dict[str, str]] = {}
    for section in config.sections():
        if not section.startswith(GAME_SECTION_PREFIX):
            continue
        name = section[len(GAME_SECTION_PREFIX) :].strip()
        if not name:
            continue
        fields: dict[str, str] = {}
        for key in config.options(section):
            fields[key] = config.get(section, key).strip()
        games[name] = fields
    return games


def get_install_override(
    name: str, game_overrides: dict[str, dict[str, str]]
) -> Path | None:
    entry = game_overrides.get(name)
    if not entry:
        return None
    path_str = entry.get("install_path", "").strip()
    if not path_str:
        return None
    path = Path(path_str).expanduser()
    if not path.is_dir():
        return None
    return path


def get_icon_override(
    name: str, game_overrides: dict[str, dict[str, str]]
) -> str | None:
    entry = game_overrides.get(name)
    if not entry:
        return None
    icon_val = entry.get("icon", "").strip()
    return icon_val if icon_val else None


# blacklist


def get_blacklist_enabled(config: Any) -> bool:
    try:
        return bool(config.getboolean(BLACKLIST_SECTION, "enabled", fallback=True))
    except (AttributeError, ValueError):
        return True


def get_blacklist_patterns(config: Any) -> list[str]:
    try:
        raw = config.get(
            BLACKLIST_SECTION,
            "patterns",
            fallback=", ".join(DEFAULT_BLACKLIST_PATTERNS),
        )
    except AttributeError:
        raw = ", ".join(DEFAULT_BLACKLIST_PATTERNS)
    return [part.strip() for part in raw.split(",") if part.strip()]


def is_blacklisted(name: str, config: Any) -> bool:
    if not get_blacklist_enabled(config):
        return False
    lowered = name.lower()
    return any(
        fnmatch.fnmatchcase(lowered, pattern.lower())
        for pattern in get_blacklist_patterns(config)
    )


# list of games currently tracked


def read_db() -> set[str]:
    if DB_FILE.is_file():
        return {
            line.strip() for line in DB_FILE.read_text().splitlines() if line.strip()
        }
    return set()


def write_db(names: set[str]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    DB_FILE.write_text("\n".join(sorted(names)) + "\n")


# default launch option detection


def detect_default_launch_options(config: configparser.ConfigParser) -> str:
    """Build default launch options from whichever tools are installed."""
    parts: list[str] = []

    steam_dir = get_steam_dir(config)
    compattools = steam_dir / "compatibilitytools.d"
    has_proton_wayland = False

    if compattools.is_dir():
        for d in compattools.iterdir():
            if not d.is_dir():
                continue
            name_lower = d.name.lower()
            if (
                "cachy" in name_lower
                or "-ge" in name_lower
                or "proton_ge" in name_lower
            ):
                has_proton_wayland = True
                break

    if not has_proton_wayland:
        try:
            result = subprocess.run(
                ["pacman", "-Q", "proton-cachyos"],
                capture_output=True,
                timeout=5,
            )
            if result.returncode == 0:
                has_proton_wayland = True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    if has_proton_wayland:
        parts.append("PROTON_ENABLE_WAYLAND=1")

    if shutil.which("game-performance"):
        parts.append("game-performance")

    if shutil.which("gamemoderun"):
        parts.append("gamemoderun")

    if shutil.which("mangohud"):
        parts.append("mangohud")

    parts.append("%command%")
    return " ".join(parts)
