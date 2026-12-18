"""Tests for CLI command implementations."""

from __future__ import annotations

import configparser
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from steam_game_watcher import commands as commands_mod


def _make_config(tmp_path: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = lambda option: option  # type: ignore[method-assign]
    cfg.add_section("paths")
    cfg.set("paths", "games_dir", str(tmp_path / "Games"))
    cfg.set("paths", "steam_dir", str(tmp_path / "Steam"))
    cfg.set("paths", "icons_dir", str(tmp_path / "icons"))
    cfg.add_section("launch")
    cfg.set("launch", "default_launch_options", "%command%")
    return cfg


def _set_argv(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["steam-game-watcher", *args])


def _patch_doctor(
    monkeypatch: pytest.MonkeyPatch,
    *,
    config_file: Path,
    steam_dir: Path,
    games_dir: Path,
    db: set[str],
    shortcuts: list[Path],
    localconfigs: list[Path],
    steam_running: bool,
    overrides: dict[str, dict[str, str]] | None = None,
) -> None:
    monkeypatch.setattr(commands_mod, "CONFIG_FILE", config_file)
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "get_steam_dir", lambda cfg: steam_dir)
    monkeypatch.setattr(commands_mod, "get_games_dir", lambda cfg: games_dir)
    monkeypatch.setattr(
        commands_mod, "read_game_overrides", lambda cfg: overrides or {}
    )
    monkeypatch.setattr(commands_mod, "find_shortcuts_files", lambda cfg: shortcuts)
    monkeypatch.setattr(
        commands_mod, "find_localconfig_files", lambda cfg: localconfigs
    )
    monkeypatch.setattr(commands_mod, "is_steam_running", lambda cfg: steam_running)
    monkeypatch.setattr(commands_mod, "read_db", lambda: db)


def test_cmd_sync_creates_games_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    games_dir = tmp_path / "nested" / "Games"
    synced: list[bool] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "get_games_dir", lambda cfg: games_dir)
    monkeypatch.setattr(commands_mod, "sync", lambda: synced.append(True))

    commands_mod.cmd_sync()

    assert games_dir.is_dir()
    assert synced == [True]


def test_cmd_list_empty(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    games_dir = tmp_path / "Games"
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "get_games_dir", lambda cfg: games_dir)
    monkeypatch.setattr(commands_mod, "read_game_overrides", lambda cfg: {})
    monkeypatch.setattr(commands_mod, "read_db", lambda: set())

    commands_mod.cmd_list()


def test_cmd_list_populated(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    games_dir = tmp_path / "Games"
    (games_dir / "GameA").mkdir(parents=True)
    (games_dir / "My Game").mkdir(parents=True)
    overrides = {
        "GameA": {"install_path": "/games/a", "icon": "icon-a"},
        "My Game": {"icon": "ns-icon"},
    }
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "get_games_dir", lambda cfg: games_dir)
    monkeypatch.setattr(commands_mod, "read_game_overrides", lambda cfg: overrides)
    monkeypatch.setattr(
        commands_mod, "read_db", lambda: {"GameA", "ns:My Game", "MissingGame"}
    )

    commands_mod.cmd_list()

    out = capsys.readouterr().out
    assert f"Games directory: {games_dir}" in out
    assert "Tracked games (3):" in out
    assert "✓  [Steam]  GameA (override, icon=icon-a)" in out
    assert "✓  [non-Steam]  My Game (icon=ns-icon)" in out
    assert "✗ (missing)  [Steam]  MissingGame" in out


def test_cmd_list_no_db(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "get_games_dir", lambda cfg: tmp_path / "Games")
    monkeypatch.setattr(commands_mod, "read_game_overrides", lambda cfg: {})
    monkeypatch.setattr(commands_mod, "read_db", lambda: set())

    commands_mod.cmd_list()

    assert "No games tracked." in capsys.readouterr().out


def test_cmd_set_defaults_steam_running(monkeypatch: pytest.MonkeyPatch) -> None:
    dirty: list[bool] = []
    defaults: list[object] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: object())
    monkeypatch.setattr(commands_mod, "is_steam_running", lambda cfg: True)
    monkeypatch.setattr(
        commands_mod, "set_dirty", lambda value=True: dirty.append(value)
    )
    monkeypatch.setattr(
        commands_mod, "set_default_launch_options", lambda cfg: defaults.append(cfg)
    )

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_set_defaults()

    assert exc.value.code == 1
    assert dirty == []
    assert defaults == []


def test_cmd_set_defaults_applies(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = object()
    dirty: list[bool] = []
    defaults: list[object] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "is_steam_running", lambda c: False)
    monkeypatch.setattr(
        commands_mod, "set_dirty", lambda value=True: dirty.append(value)
    )
    monkeypatch.setattr(
        commands_mod, "set_default_launch_options", lambda c: defaults.append(c)
    )

    commands_mod.cmd_set_defaults()

    assert dirty == [True]
    assert defaults == [cfg]
    assert capsys.readouterr().out == ""


def test_cmd_config_display(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _make_config(tmp_path)
    config_file = tmp_path / "config.ini"
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "CONFIG_FILE", config_file)
    _set_argv(monkeypatch, "config")

    commands_mod.cmd_config()

    out = capsys.readouterr().out
    assert f"Config file: {config_file}" in out
    assert "  games_dir = " in out
    assert "  default_launch_options = %command%" in out


def test_cmd_config_sets_path_and_launch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))

    _set_argv(monkeypatch, "config", "paths.games_dir", "~/NewGames")
    commands_mod.cmd_config()
    assert cfg.get("paths", "games_dir") == str(Path("~/NewGames").expanduser())

    _set_argv(
        monkeypatch,
        "config",
        "launch.default_launch_options",
        "gamemoderun",
        "%command%",
    )
    commands_mod.cmd_config()
    assert cfg.get("launch", "default_launch_options") == "gamemoderun %command%"
    assert saved == [cfg, cfg]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("config", "paths.bad", "/tmp/x"), "Unknown path key: bad"),
        (("config", "launch.bad", "x"), "Unknown launch key: bad"),
        (("config", "other.key"), "Usage: steam-game-watcher config"),
    ],
)
def test_cmd_config_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    args: tuple[str, ...],
    message: str,
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    _set_argv(monkeypatch, *args)

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_config()

    assert exc.value.code == 1
    assert message in capsys.readouterr().out
    assert saved == []


def test_cmd_detect_up_to_date(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "detect_default_launch_options", lambda c: "same")
    monkeypatch.setattr(commands_mod, "get_default_launch_options", lambda c: "same")
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    _set_argv(monkeypatch, "detect")

    commands_mod.cmd_detect()

    out = capsys.readouterr().out
    assert "Config is already up to date." in out
    assert saved == []


def test_cmd_detect_without_force(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "detect_default_launch_options", lambda c: "new")
    monkeypatch.setattr(commands_mod, "get_default_launch_options", lambda c: "old")
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    _set_argv(monkeypatch, "detect")

    commands_mod.cmd_detect()

    out = capsys.readouterr().out
    assert "To update, run: steam-game-watcher detect --force" in out
    assert cfg.get("launch", "default_launch_options") == "%command%"
    assert saved == []


def test_cmd_detect_with_force(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "detect_default_launch_options", lambda c: "new")
    monkeypatch.setattr(commands_mod, "get_default_launch_options", lambda c: "old")
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    _set_argv(monkeypatch, "detect", "--force")

    commands_mod.cmd_detect()

    assert cfg.get("launch", "default_launch_options") == "new"
    assert saved == [cfg]
    out = capsys.readouterr().out
    assert "Updated config to: new" in out
    assert "set-defaults" in out


def test_cmd_games_listing_forms(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: None)
    _set_argv(monkeypatch, "games")
    commands_mod.cmd_games()
    assert "No game overrides set." in capsys.readouterr().out

    cfg.add_section("game: GameA")
    cfg.set("game: GameA", "install_path", "/games/a")
    cfg.set("game: GameA", "icon", "icon-a")
    cfg.add_section("game: GameB")
    cfg.set("game: GameB", "icon", "icon-b")

    _set_argv(monkeypatch, "games")
    commands_mod.cmd_games()
    out = capsys.readouterr().out
    assert "Game overrides:" in out
    assert "GameA  (install=/games/a, icon=icon-a)" in out
    assert "GameB  (icon=icon-b)" in out

    _set_argv(monkeypatch, "games", "list")
    commands_mod.cmd_games()
    out = capsys.readouterr().out
    assert "GameA  (install=/games/a, icon=icon-a)" in out

    cfg.remove_section("game: GameA")
    cfg.remove_section("game: GameB")
    _set_argv(monkeypatch, "games", "list")
    commands_mod.cmd_games()
    assert "No game overrides set." in capsys.readouterr().out


def test_cmd_games_set_install_and_icon(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    install_dir = tmp_path / "GameA"
    install_dir.mkdir()

    _set_argv(monkeypatch, "games", "set-install", "GameA", str(install_dir))
    commands_mod.cmd_games()
    assert cfg.get("game: GameA", "install_path") == str(install_dir)

    _set_argv(monkeypatch, "games", "set-icon", "GameA", "custom-icon")
    commands_mod.cmd_games()
    assert cfg.get("game: GameA", "icon") == "custom-icon"
    assert saved == [cfg, cfg]

    _set_argv(
        monkeypatch,
        "games",
        "set-icon",
        "GameB",
        "other-icon",
    )
    commands_mod.cmd_games()
    assert cfg.get("game: GameB", "icon") == "other-icon"


def test_cmd_games_set_install_missing_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))
    _set_argv(
        monkeypatch,
        "games",
        "set-install",
        "GameA",
        str(tmp_path / "missing"),
    )

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_games()

    assert exc.value.code == 1
    assert not cfg.has_section("game: GameA")
    assert saved == []


def test_cmd_games_show_missing_and_present(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    _set_argv(monkeypatch, "games", "show", "GameA")

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_games()
    assert exc.value.code == 1
    assert "No override found for 'GameA'" in capsys.readouterr().out

    cfg.add_section("game: GameA")
    cfg.set("game: GameA", "icon", "icon-a")
    _set_argv(monkeypatch, "games", "show", "GameA")
    commands_mod.cmd_games()
    out = capsys.readouterr().out
    assert "[game: GameA]" in out
    assert "  icon = icon-a" in out


def test_cmd_games_remove_errors_and_fields(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _make_config(tmp_path)
    saved: list[configparser.ConfigParser] = []
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(commands_mod, "save_config", lambda c: saved.append(c))

    _set_argv(monkeypatch, "games", "remove", "Nope")
    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_games()
    assert exc.value.code == 1
    assert "No override found for 'Nope'" in capsys.readouterr().out

    cfg.add_section("game: GameA")
    cfg.set("game: GameA", "install_path", "/games/a")
    cfg.set("game: GameA", "icon", "icon-a")
    _set_argv(monkeypatch, "games", "remove", "GameA", "missing_field")
    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_games()
    assert exc.value.code == 1
    assert "Field 'missing_field' not set for 'GameA'" in capsys.readouterr().out
    assert saved == []

    _set_argv(monkeypatch, "games", "remove", "GameA", "icon")
    commands_mod.cmd_games()
    assert cfg.has_section("game: GameA")
    assert not cfg.has_option("game: GameA", "icon")
    assert "Removed icon for 'GameA'" in capsys.readouterr().out

    _set_argv(monkeypatch, "games", "remove", "GameA", "install_path")
    commands_mod.cmd_games()
    assert not cfg.has_section("game: GameA")
    assert saved == [cfg, cfg]

    cfg.add_section("game: GameB")
    cfg.set("game: GameB", "icon", "icon-b")
    _set_argv(monkeypatch, "games", "remove", "GameB")
    commands_mod.cmd_games()
    assert not cfg.has_section("game: GameB")
    assert "Removed all overrides for 'GameB'" in capsys.readouterr().out


def test_cmd_games_usage_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = _make_config(tmp_path)
    monkeypatch.setattr(commands_mod, "load_config", lambda: cfg)
    _set_argv(monkeypatch, "games", "unknown")

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_games()

    assert exc.value.code == 1
    assert "Usage: steam-game-watcher games" in capsys.readouterr().out


def test_cmd_doctor_all_checks_pass(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_file = tmp_path / "config.ini"
    config_file.write_text("")
    steam_dir = tmp_path / "Steam"
    steamapps = steam_dir / "steamapps"
    steamapps.mkdir(parents=True)
    (steamapps / "libraryfolders.vdf").write_text("")
    (steamapps / "appmanifest_1.acf").write_text("")
    games_dir = tmp_path / "Games"
    (games_dir / "GameA").mkdir(parents=True)

    _patch_doctor(
        monkeypatch,
        config_file=config_file,
        steam_dir=steam_dir,
        games_dir=games_dir,
        db={"GameA"},
        shortcuts=[tmp_path / "shortcuts.vdf"],
        localconfigs=[tmp_path / "localconfig.vdf"],
        steam_running=False,
        overrides={"GameA": {"icon": "icon-a"}},
    )
    monkeypatch.setattr(
        commands_mod,
        "shutil",
        SimpleNamespace(which=lambda name: f"/usr/bin/{name}"),
    )
    monkeypatch.setattr(
        commands_mod,
        "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: object())),
    )
    monkeypatch.setattr(commands_mod.os, "access", lambda path, mode: True)

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_doctor()

    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "✓ inotifywait" in out
    assert "✓ Pillow (icon conversion)" in out
    assert "✓ ImageMagick convert" in out
    assert "✓ all tracked game folders present" in out
    assert "✓ All checks passed" in out


def test_cmd_doctor_warnings_and_info(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    steam_dir = tmp_path / "Steam"
    steam_dir.mkdir()
    games_dir = tmp_path / "Games"

    _patch_doctor(
        monkeypatch,
        config_file=tmp_path / "missing.ini",
        steam_dir=steam_dir,
        games_dir=games_dir,
        db={"Missing"},
        shortcuts=[],
        localconfigs=[],
        steam_running=True,
    )
    monkeypatch.setattr(
        commands_mod,
        "shutil",
        SimpleNamespace(
            which=lambda name: "/usr/bin/inotifywait" if name == "inotifywait" else None
        ),
    )
    monkeypatch.setattr(
        commands_mod,
        "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: None)),
    )
    monkeypatch.setattr(commands_mod.os, "access", lambda path, mode: True)

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_doctor()

    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "! Pillow not installed (optional)" in out
    assert "· ImageMagick convert not found (optional)" in out
    assert "! config file missing:" in out
    assert "! libraryfolders.vdf not found" in out
    assert "· no installed game manifests" in out
    assert "games directory will be created" in out
    assert "! no shortcuts.vdf found" in out
    assert "! no localconfig.vdf found" in out
    assert "! Steam is running" in out
    assert "! missing folder: Missing" in out
    assert "warning(s)" in out
    assert "info" in out


def test_cmd_doctor_errors_games_dir_not_writable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_file = tmp_path / "config.ini"
    config_file.write_text("")
    steam_dir = tmp_path / "Steam"
    steam_dir.mkdir()
    games_dir = tmp_path / "Games"
    games_dir.mkdir()

    _patch_doctor(
        monkeypatch,
        config_file=config_file,
        steam_dir=steam_dir,
        games_dir=games_dir,
        db=set(),
        shortcuts=[],
        localconfigs=[],
        steam_running=False,
    )
    monkeypatch.setattr(
        commands_mod, "shutil", SimpleNamespace(which=lambda name: None)
    )
    monkeypatch.setattr(
        commands_mod,
        "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: object())),
    )
    monkeypatch.setattr(commands_mod.os, "access", lambda path, mode: False)

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_doctor()

    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "✗ inotifywait (REQUIRED)" in out
    assert "✗ games directory not writable:" in out
    assert "error(s)" in out


def test_cmd_doctor_errors_games_parent_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    steam_dir = tmp_path / "Steam"
    games_dir = tmp_path / "missing-parent" / "Games"

    _patch_doctor(
        monkeypatch,
        config_file=tmp_path / "missing.ini",
        steam_dir=steam_dir,
        games_dir=games_dir,
        db={"GameA"},
        shortcuts=[],
        localconfigs=[],
        steam_running=False,
    )
    monkeypatch.setattr(
        commands_mod, "shutil", SimpleNamespace(which=lambda name: None)
    )
    monkeypatch.setattr(
        commands_mod,
        "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: None)),
    )
    monkeypatch.setattr(commands_mod.os, "access", lambda path, mode: False)

    with pytest.raises(SystemExit) as exc:
        commands_mod.cmd_doctor()

    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "✗ Steam directory missing:" in out
    assert "✗ games directory parent not writable:" in out
    assert "error(s)" in out
