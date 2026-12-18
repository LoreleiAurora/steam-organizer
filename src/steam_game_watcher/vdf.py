"""Parse and write Valve's text and binary VDF formats."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path


# text VDF


def parse_vdf(text: str) -> dict[str, Any]:
    """Parse a text VDF string into a nested dict."""
    tokens = _tokenize_vdf(text)
    result, _ = _parse_vdf_tokens(tokens, 0)
    return result


def _tokenize_vdf(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "{":
            tokens.append("{")
            i += 1
        elif c == "}":
            tokens.append("}")
            i += 1
        elif c == '"':
            i += 1
            buf: list[str] = []
            while i < len(text):
                if text[i] == "\\" and i + 1 < len(text):
                    buf.append(text[i + 1])
                    i += 2
                elif text[i] == '"':
                    break
                else:
                    buf.append(text[i])
                    i += 1
            tokens.append("".join(buf))
            i += 1
        else:
            buf = []
            while i < len(text) and text[i] not in ' \t\r\n{}"':
                buf.append(text[i])
                i += 1
            tokens.append("".join(buf))
    return tokens


def _parse_vdf_tokens(tokens: list[str], pos: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while pos < len(tokens):
        token = tokens[pos]
        if token == "}":
            return result, pos + 1
        key = token
        pos += 1
        if pos >= len(tokens):
            break
        if tokens[pos] == "{":
            child, pos = _parse_vdf_tokens(tokens, pos + 1)
            result[key] = child
        else:
            result[key] = tokens[pos]
            pos += 1
    return result, pos


def serialize_vdf(d: dict[str, Any], indent: int = 0) -> str:
    lines: list[str] = []
    pad = "\t" * indent
    for key, val in d.items():
        if isinstance(val, dict):
            lines.append(f'{pad}"{key}"')
            lines.append(f"{pad}{{")
            lines.append(serialize_vdf(val, indent + 1))
            lines.append(f"{pad}}}")
        else:
            lines.append(f'{pad}"{key}"\t\t"{val}"')
    return "\n".join(lines)


def write_vdf(path: Path, data: dict[str, Any]) -> None:
    content = '"UserLocalConfigStore"\n{\n'
    content += serialize_vdf(data, 1)
    content += "\n}\n"
    path.write_text(content)


# binary VDF used by shortcuts.vdf


def parse_binary_vdf(data: bytes) -> dict[str, Any]:
    """Parse binary VDF format used by shortcuts.vdf."""

    def read_str(pos: int) -> tuple[str, int]:
        end = data.index(b"\x00", pos)
        return data[pos:end].decode("utf-8", "replace"), end + 1

    def parse_map(pos: int) -> tuple[dict[str, Any], int]:
        result: dict[str, Any] = {}
        while pos < len(data):
            btype = data[pos]
            if btype == 0x08:
                return result, pos + 1
            elif btype == 0x00:
                pos += 1
                key, pos = read_str(pos)
                dict_value, pos = parse_map(pos)
                result[key] = dict_value
            elif btype == 0x01:
                pos += 1
                key, pos = read_str(pos)
                str_value, pos = read_str(pos)
                result[key] = str_value
            elif btype == 0x02:
                pos += 1
                key, pos = read_str(pos)
                int_value = struct.unpack_from("<i", data, pos)[0]
                pos += 4
                result[key] = int_value
            else:
                break
        return result, pos

    root, _ = parse_map(0)
    return root


# launch options helpers


def get_app_launch_options(config: dict[str, Any], appid: str) -> str | None:
    try:
        apps = (
            config.get("Software", {}).get("Valve", {}).get("Steam", {}).get("apps", {})
        )
    except AttributeError:
        return None
    app = apps.get(appid)
    if not isinstance(app, dict):
        return None
    value = app.get("LaunchOptions")
    return value if isinstance(value, str) else None


def _ensure_dict(parent: dict[str, Any], key: str) -> dict[str, Any]:
    value = parent.get(key)
    if not isinstance(value, dict):
        value = {}
        parent[key] = value
    return value


def ensure_app_entry(config: dict[str, Any], appid: str) -> dict[str, Any]:
    software = _ensure_dict(config, "Software")
    valve = _ensure_dict(software, "Valve")
    steam = _ensure_dict(valve, "Steam")
    apps = _ensure_dict(steam, "apps")
    return _ensure_dict(apps, appid)
