#!/usr/bin/env python3
"""Print the CHANGELOG.md section for one version."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def changelog_section(text: str, version: str) -> str | None:
    match = re.search(
        r"^## " + re.escape(version) + r"\n\n(.*?)(?=^## |\Z)",
        text,
        re.S | re.M,
    )
    return match.group(1).rstrip() if match else None


def main(root: Path = ROOT) -> int:
    if len(sys.argv) != 2:
        print("usage: release-notes.py <version>", file=sys.stderr)
        return 1
    version = sys.argv[1]
    text = (root / "CHANGELOG.md").read_text()
    section = changelog_section(text, version)
    if section is None:
        print(f"no changelog section for {version}", file=sys.stderr)
        return 1
    print(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
