# pacman-repo

Arch Linux packages for Lorelei Aurora applications. The repo lives on
GitHub Releases; add it to `/etc/pacman.conf` and install with pacman.

## Setup

```
[lorelei]
SigLevel = Optional
Server = https://github.com/LoreleiAurora/pacman-repo/releases/latest/download

[lorelei-beta]
SigLevel = Optional
Server = https://github.com/LoreleiAurora/pacman-repo/releases/download/beta
```

Each release also publishes `lorelei.gpg`; users who want strict
signing can import it into their pacman keyring and pin the published
fingerprint.

Then run `sudo pacman -Syu`.

## Packages

List and install:

```
pacman -Sl lorelei
sudo pacman -S lorelei/steam-game-watcher
```

The dev build lives in `lorelei-beta`:

```
sudo pacman -S lorelei-beta/steam-game-watcher-git
```

## How it is built

`steam-game-watcher` is built from the matching release tarball
(`steam-organizer-v<version>.tar.gz`) on a fresh Arch container, so the
package always matches the GitHub release. `steam-game-watcher-git` is
built from `main` in a separate beta-style channel. Rebuilding is
automatic when a package's declared dependencies change; use **Build
Pacman Repo** with `rebuild_all` to force a full rebuild.
