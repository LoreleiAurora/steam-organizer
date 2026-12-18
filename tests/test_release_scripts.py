"""Tests for the changeset release scripts."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

    import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"


def _load_script(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_repo(tmp_path: Path, version: str = "1.0.0") -> Path:
    (tmp_path / ".changeset").mkdir()
    init_file = tmp_path / "src" / "steam_game_watcher" / "__init__.py"
    init_file.parent.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "steam-game-watcher"\nversion = "{version}"\n'
    )
    init_file.write_text(f'"""Package."""\n\n__version__ = "{version}"\n')
    return tmp_path


def _write_changeset(root: Path, name: str, kind: str, text: str) -> Path:
    path = root / ".changeset" / name
    path.write_text(f"---\n{kind}\n---\n{text}\n")
    return path


def test_collect_changesets_skips_readme_and_invalid_entries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _load_script("prepare_release_collect", "prepare-release.py")
    root = _make_repo(tmp_path)
    (root / ".changeset" / "README.md").write_text("docs")
    (root / ".changeset" / "malformed.md").write_text("not front matter")
    _write_changeset(root, "unknown.md", "huge", "Bad bump")
    _write_changeset(root, "empty.md", "patch", "   ")
    good = _write_changeset(root, "good.md", "minor", "Useful change")

    entries, bumps = release.collect_changesets(root / ".changeset")

    assert entries == ["Useful change"]
    assert bumps == [1]
    assert not good.exists()
    assert (root / ".changeset" / "README.md").exists()
    assert (root / ".changeset" / "malformed.md").exists()
    assert (root / ".changeset" / "unknown.md").exists()
    assert (root / ".changeset" / "empty.md").exists()
    out = capsys.readouterr().out
    assert "ignoring malformed changeset: malformed.md" in out
    assert "ignoring unknown.md: unknown bump type 'huge'" in out
    assert "ignoring empty.md: empty description" in out


def test_next_version_bumps_and_first_release() -> None:
    release = _load_script("prepare_release_versions", "prepare-release.py")

    assert release.next_version("1.2.3", [0], True) == "1.2.4"
    assert release.next_version("1.2.3", [1], True) == "1.3.0"
    assert release.next_version("1.2.3", [2], True) == "2.0.0"
    assert release.next_version("1.2.3", [0, 2], True) == "2.0.0"
    assert release.next_version("1.0.0", [2], False) == "1.0.0"
    assert release.next_version("1.0-SNAPSHOT", [1], False) == "1.0.0"
    assert release.next_version("1.0", [0], False) == "1.0.0"


def test_prepare_release_first_release_keeps_base_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release = _load_script("prepare_release_first", "prepare-release.py")
    root = _make_repo(tmp_path, "1.0.0")
    _write_changeset(root, "b.md", "minor", "Second entry")
    _write_changeset(root, "a.md", "patch", "First entry")
    checked_tags: list[str] = []

    def fake_tag_exists(tag: str) -> bool:
        checked_tags.append(tag)
        return False

    monkeypatch.setattr(release, "subprocess_tag_exists", fake_tag_exists)

    assert release.main(root) == 0

    assert checked_tags == ["v1.0.0"]
    assert 'version = "1.0.0"' in (root / "pyproject.toml").read_text()
    init_text = (root / "src" / "steam_game_watcher" / "__init__.py").read_text()
    assert '__version__ = "1.0.0"' in init_text
    changelog = (root / "CHANGELOG.md").read_text()
    assert changelog == ("# Changelog\n\n## 1.0.0\n\n- First entry\n- Second entry\n\n")
    assert not (root / ".changeset" / "a.md").exists()
    assert not (root / ".changeset" / "b.md").exists()
    assert "prepared 1.0.0 -> 1.0.0" in capsys.readouterr().out


def test_prepare_release_bumps_version_and_prepends_changelog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release = _load_script("prepare_release_bump", "prepare-release.py")
    root = _make_repo(tmp_path, "1.2.3")
    (root / "CHANGELOG.md").write_text("# Changelog\n\n## 1.2.3\n\n- Old entry\n\n")
    changeset = _write_changeset(root, "next.md", "major", "Breaking change")
    monkeypatch.setattr(release, "subprocess_tag_exists", lambda tag: True)

    assert release.main(root) == 0

    assert 'version = "2.0.0"' in (root / "pyproject.toml").read_text()
    init_text = (root / "src" / "steam_game_watcher" / "__init__.py").read_text()
    assert '__version__ = "2.0.0"' in init_text
    assert (root / "CHANGELOG.md").read_text() == (
        "# Changelog\n\n## 2.0.0\n\n- Breaking change\n\n## 1.2.3\n\n- Old entry\n\n"
    )
    assert not changeset.exists()
    assert "prepared 1.2.3 -> 2.0.0" in capsys.readouterr().out


def test_prepare_release_no_changesets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = _load_script("prepare_release_none", "prepare-release.py")
    root = _make_repo(tmp_path)

    assert release.main(root) == 0

    assert "no-changesets" in capsys.readouterr().out
    assert 'version = "1.0.0"' in (root / "pyproject.toml").read_text()
    assert not (root / "CHANGELOG.md").exists()


def test_release_notes_extracts_section(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    notes = _load_script("release_notes", "release-notes.py")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "## 1.1.0\n\n"
        "- Added thing\n"
        "- Fixed thing\n\n"
        "## 1.0.0\n\n"
        "- Old thing\n"
    )
    monkeypatch.setattr(sys, "argv", ["release-notes.py", "1.1.0"])

    assert notes.main(tmp_path) == 0
    assert capsys.readouterr().out == "- Added thing\n- Fixed thing\n"

    monkeypatch.setattr(sys, "argv", ["release-notes.py", "9.9.9"])
    assert notes.main(tmp_path) == 1
    assert "no changelog section for 9.9.9" in capsys.readouterr().err

    monkeypatch.setattr(sys, "argv", ["release-notes.py"])
    assert notes.main(tmp_path) == 1
    assert "usage: release-notes.py <version>" in capsys.readouterr().err
