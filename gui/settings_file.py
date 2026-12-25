"""Save settings to config.yaml without losing the notes in the file."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import yaml


def _text(value) -> str:
    """One value, written the YAML way."""
    return "null" if value is None else yaml.safe_dump(value, allow_unicode=True).splitlines()[0]


def update_config_text(text: str, values: dict) -> str:
    """Put new values in the text of config.yaml.

    `values` looks like {'location': 'Deinze', 'battery': {'min_soc': 10}}.
    """
    expected = yaml.safe_load(text) or {}
    lines = text.splitlines()
    for key, value in values.items():
        if isinstance(value, dict):
            for name, item in value.items():
                _set_line(lines, name, item, section=key)
            section = expected.get(key) or {}
            expected[key] = {**section, **value}
        else:
            _set_line(lines, key, value)
            expected[key] = value

    result = "\n".join(lines) + "\n"
    try:
        if yaml.safe_load(result) == expected:
            return result
    except yaml.YAMLError:
        pass
    # An unusual layout: write a plain file. Correct values matter more than notes.
    return yaml.safe_dump(copy.deepcopy(expected), sort_keys=False, allow_unicode=True)


def _set_line(lines: list[str], key: str, value, section: str | None = None) -> None:
    start, end, indent = 0, len(lines), ""
    if section is not None:
        header = next((i for i, line in enumerate(lines)
                       if re.match(rf"{re.escape(section)}\s*:", line)), None)
        if header is None:
            lines += ["", f"{section}:"]
            header = len(lines) - 1
        start = header + 1
        end = next((i for i in range(start, len(lines)) if re.match(r"[^\s#]", lines[i])), len(lines))
        indent = next((m.group(1) for line in lines[start:end]
                       if (m := re.match(r"(\s+)[^\s#]", line))), "  ")

    for i in range(start, end):
        match = re.match(rf"({indent}{re.escape(key)}\s*:\s*)([^#]*?)(\s+#.*)?$", lines[i])
        if match:
            old, note = match.group(2), match.group(3) or ""
            new = _text(value)
            if note:  # keep the notes lined up
                note = " " * max(1, len(old) + len(note) - len(note.lstrip()) - len(new)) + note.lstrip()
            lines[i] = f"{indent}{key}: {new}{note}"
            return
    lines.insert(start if section is not None else end, f"{indent}{key}: {_text(value)}")


def save_settings(path: Path, values: dict) -> None:
    text = path.read_text(encoding='utf-8-sig') if path.exists() else ""
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(update_config_text(text, values), encoding='utf-8')
    temp.replace(path)
