# Changelog

## 0.2.0

- Keep ~/Games/<game>/ in sync with your Steam libraries: symlinks, launchers, folder icons, and launch options; install from the pacman repo at pacman.l5i.me.

## 0.1.0

- Keep `~/Games/<game>/` in sync with your Steam libraries: symlinks to install and compatdata directories, `.desktop` launchers, and folder icons.
- Fill in default launch options for games that don't have any, checking for CachyOS Proton, game-performance, gamemoderun, and mangohud.
- Support non-Steam shortcuts from `shortcuts.vdf`, plus per-game install path and icon overrides in `config.ini`.
- Install from the pacman repo at pacman.l5i.me: release packages build automatically from tags, alongside `-git` builds from main.
- Releases run from changesets: the workflow opens a release PR, and merging it tags the version, publishes the GitHub release, and refreshes the pacman package.
