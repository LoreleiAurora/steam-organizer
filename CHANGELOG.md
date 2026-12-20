# Changelog

## 0.2.0

- Add a configurable blacklist that skips Steam runtimes and tools like Proton and Steam Linux Runtime by default
- Read game icons from Steam's modern librarycache layout so they get installed into hicolor
- Write newly added config defaults back to config.ini so existing installs pick up new options without manual edits

## 0.1.0

- Keep `~/Games/<game>/` in sync with your Steam libraries: symlinks to install and compatdata directories, `.desktop` launchers, and folder icons.
- Fill in default launch options for games that don't have any, checking for CachyOS Proton, game-performance, gamemoderun, and mangohud.
- Support non-Steam shortcuts from `shortcuts.vdf`, plus per-game install path and icon overrides in `config.ini`.
- Install from the pacman repo at pacman.l5i.me: release packages build automatically from tags, alongside `-git` builds from main.
- Releases run from changesets: the workflow opens a release PR, and merging it tags the version, publishes the GitHub release, and refreshes the pacman package.
