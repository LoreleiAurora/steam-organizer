# Steam Game Watcher

Keeps `~/Games/<game>/` in sync with your Steam library. Each installed game gets a folder with symlinks to its install directory and compatdata, plus a `.desktop` launcher and a `.directory` file so file managers show the game icon.

It also picks up non-Steam shortcuts from `shortcuts.vdf`, fills in default launch options for games that don't have any, and supports per-game install path and icon overrides in `config.ini`.

## What it does

- Creates and updates symlinks for game installs and compatdata
- Reads non-Steam shortcuts from `shortcuts.vdf`
- Looks for icons in Steam's library cache and installs them into hicolor, converting with Pillow or ImageMagick when needed
- Writes `.desktop` launchers and `.directory` icon metadata
- Skips Steam tools and runtimes like Proton, Steam Linux Runtime, and Steamworks Shared by default, with a configurable `[blacklist]` section
- Applies default launch options once Steam is closed and the game list changed, checking for CachyOS Proton, game-performance, gamemoderun, and mangohud
- Cleans up managed files for games that are no longer tracked, without touching other files in the folder

## Install

### Arch Linux

Packages are served from a pacman repo at [pacman.l5i.me](https://pacman.l5i.me/):

```
[lorelei]
SigLevel = Optional
Server = https://pacman.l5i.me/
```

Add that to `/etc/pacman.conf`, then:

```bash
sudo pacman -Syu
sudo pacman -S lorelei/steam-game-watcher           # release build
sudo pacman -S lorelei/steam-game-watcher-git       # dev build from main
systemctl --user daemon-reload
systemctl --user enable --now steam-game-watcher
```

The package installs both user units under `/usr/lib/systemd/user/`. Use `steam-game-watcher-sync.service` for manual or timer-driven one-shot syncs.

### From source

```bash
make install
cp systemd/steam-game-watcher.service ~/.config/systemd/user/
cp systemd/steam-game-watcher-sync.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now steam-game-watcher
```

Config lives in `~/.config/steam-game-watcher/config.ini` and is created on first run.

## Usage

```bash
steam-game-watcher              # start the watcher (default)
steam-game-watcher sync         # run one sync and exit
steam-game-watcher list         # list tracked games
steam-game-watcher set-defaults # apply launch options (Steam must be closed)
steam-game-watcher games list   # manage per-game overrides
steam-game-watcher config       # view or change config.ini
steam-game-watcher detect       # detect launch options from installed tools
steam-game-watcher doctor       # check dependencies, paths, and Steam data
```

## Releasing

If a change affects users, add a file under `.changeset/` (see `.changeset/README.md`). On merge to `main`, the release workflow opens a `chore(release): X.Y.Z` PR that bumps the version in `pyproject.toml` and `src/steam_game_watcher/__init__.py` and adds the entries to `CHANGELOG.md`. Merging that PR tags `vX.Y.Z` and publishes a GitHub release with the built wheel and sdist. The [pacman repo](https://pacman.l5i.me/) gets the matching package automatically.
