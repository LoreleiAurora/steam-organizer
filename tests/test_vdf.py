"""Tests for VDF parsing and serialization."""

from pathlib import Path
from typing import Any

from steam_game_watcher.vdf import (
    ensure_app_entry,
    get_app_launch_options,
    parse_binary_vdf,
    parse_vdf,
    serialize_vdf,
    write_vdf,
)


def test_parse_text_vdf() -> None:
    text = '"UserLocalConfigStore"\n{\n\t"key"\t\t"value"\n}\n'
    result = parse_vdf(text)
    assert result == {"UserLocalConfigStore": {"key": "value"}}


def test_parse_text_vdf_nested() -> None:
    text = (
        '"UserLocalConfigStore"\n'
        "{\n"
        '\t"Software"\n'
        "\t{\n"
        '\t\t"Valve"\n'
        "\t\t{\n"
        '\t\t\t"Steam"\n'
        "\t\t\t{\n"
        '\t\t\t\t"apps"\n'
        "\t\t\t\t{\n"
        '\t\t\t\t\t"10"\n'
        "\t\t\t\t\t{\n"
        '\t\t\t\t\t\t"LaunchOptions"\t\t"%command%"\n'
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t}\n"
        "}\n"
    )
    parsed = parse_vdf(text)
    root = parsed["UserLocalConfigStore"]
    assert get_app_launch_options(root, "10") == "%command%"


def test_serialize_vdf_roundtrip() -> None:
    data: dict[str, Any] = {
        "Software": {
            "Valve": {
                "Steam": {
                    "apps": {"10": {"LaunchOptions": "%command%"}},
                }
            }
        }
    }
    text = '"UserLocalConfigStore"\n{\n' + serialize_vdf(data, 1) + "\n}\n"
    parsed = parse_vdf(text)
    assert parsed == {"UserLocalConfigStore": data}


def test_write_vdf(tmp_path: Path) -> None:
    path = tmp_path / "localconfig.vdf"
    data = {"Software": {"Valve": {"Steam": {"apps": {"10": {}}}}}}
    write_vdf(path, data)
    parsed = parse_vdf(path.read_text())
    assert parsed["UserLocalConfigStore"] == data


def test_parse_binary_vdf() -> None:
    # Minimal binary VDF: {"shortcuts": {"0": {"AppName": "Test"}}}
    data = b"\x00shortcuts\x00\x000\x00\x01AppName\x00Test\x00\x08\x08"
    result = parse_binary_vdf(data)
    assert result["shortcuts"]["0"]["AppName"] == "Test"


def test_parse_binary_vdf_empty() -> None:
    assert parse_binary_vdf(b"") == {}


def test_get_app_launch_options_missing() -> None:
    assert get_app_launch_options({}, "10") is None
    assert get_app_launch_options({"Software": "not-a-dict"}, "10") is None
    assert get_app_launch_options({"Software": {"Valve": {}}}, "10") is None


def test_ensure_app_entry_creates_nested_dicts() -> None:
    root: dict[str, Any] = {}
    entry = ensure_app_entry(root, "10")
    entry["LaunchOptions"] = "%command%"
    assert root == {
        "Software": {
            "Valve": {"Steam": {"apps": {"10": {"LaunchOptions": "%command%"}}}}
        }
    }


def test_ensure_app_entry_replaces_bad_values() -> None:
    root: dict[str, Any] = {"Software": "bad"}
    entry = ensure_app_entry(root, "10")
    entry["LaunchOptions"] = "%command%"
    assert isinstance(root["Software"], dict)
    assert get_app_launch_options(root, "10") == "%command%"


def test_parse_text_vdf_escapes_and_unquoted_tokens() -> None:
    assert parse_vdf(r'"key" "a\"b\\c"') == {"key": 'a"b\\c'}
    assert parse_vdf("key value") == {"key": "value"}


def test_parse_text_vdf_dangling_key() -> None:
    assert parse_vdf('"dangling"') == {}


def test_parse_binary_vdf_unknown_type() -> None:
    assert parse_binary_vdf(b"\x03bad") == {}
