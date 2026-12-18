#!/usr/bin/env python3
"""Turn .changeset/*.md files into a version bump and changelog entry.

Updates pyproject.toml and src/steam_game_watcher/__init__.py, prepends
the entries to CHANGELOG.md, and removes the changeset files it used.
Prints 'no-changesets' if there is nothing to do.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

BUMP = {"patch": 0, "minor": 1, "major": 2}
ROOT = Path(__file__).resolve().parents[2]
VERSION_RE = re.compile(r'^version\s*=\s*"([^"]+)"', re.M)


def collect_changesets(csdir: Path) -> tuple[list[str], list[int]]:
    entries: list[str] = []
    bumps: list[int] = []
    for path in sorted(csdir.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", path.read_text(), re.S)
        if not match:
            print(f"ignoring malformed changeset: {path.name}")
            continue
        kind = match.group(1).strip().lower()
        description = match.group(2).strip()
        if kind not in BUMP:
            print(f"ignoring {path.name}: unknown bump type {kind!r}")
            continue
        if not description:
            print(f"ignoring {path.name}: empty description")
            continue
        bumps.append(BUMP[kind])
        entries.append(description)
        path.unlink()
    return entries, bumps


def parse_version(version: str) -> tuple[int, int, int]:
    match = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", version)
    if not match:
        raise ValueError(f"Unsupported version: {version}")
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3) or 0)
    return major, minor, patch


def next_version(current: str, bumps: list[int], tag_exists: bool) -> str:
    major, minor, patch = parse_version(current)
    if tag_exists:
        top = max(bumps)
        if top == 2:
            major, minor, patch = major + 1, 0, 0
        elif top == 1:
            minor, patch = minor + 1, 0
        else:
            patch += 1
    return f"{major}.{minor}.{patch}"


def write_version_files(root: Path, version: str) -> None:
    pyproject = root / "pyproject.toml"
    text = pyproject.read_text()
    updated, count = re.subn(
        r'^(version\s*=\s*")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        text,
        count=1,
        flags=re.M,
    )
    if count != 1:
        raise ValueError(f"Could not find version in {pyproject}")
    pyproject.write_text(updated)

    init_file = root / "src" / "steam_game_watcher" / "__init__.py"
    init_text = init_file.read_text()
    updated_init, count = re.subn(
        r'^(__version__\s*=\s*")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        init_text,
        count=1,
        flags=re.M,
    )
    if count != 1:
        raise ValueError(f"Could not find __version__ in {init_file}")
    init_file.write_text(updated_init)


def prepend_changelog(root: Path, version: str, entries: list[str]) -> None:
    changelog = root / "CHANGELOG.md"
    section = (
        f"## {version}\n\n" + "\n".join(f"- {entry}" for entry in entries) + "\n\n"
    )
    old = changelog.read_text() if changelog.exists() else "# Changelog\n\n"
    if old.startswith("# Changelog"):
        changelog.write_text(
            old.replace("# Changelog\n\n", f"# Changelog\n\n{section}", 1)
        )
    else:
        changelog.write_text(section + old)


def subprocess_tag_exists(tag: str) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def main(root: Path = ROOT) -> int:
    csdir = root / ".changeset"
    entries, bumps = collect_changesets(csdir)
    if not entries:
        print("no-changesets")
        return 0

    pyproject = root / "pyproject.toml"
    match = VERSION_RE.search(pyproject.read_text())
    if not match:
        raise ValueError(f"Could not find version in {pyproject}")
    current = match.group(1)
    major, minor, patch = parse_version(current)
    base_version = f"{major}.{minor}.{patch}"
    version = next_version(
        current,
        bumps,
        subprocess_tag_exists(f"v{base_version}"),
    )

    write_version_files(root, version)
    prepend_changelog(root, version, entries)

    print(f"prepared {current} -> {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
