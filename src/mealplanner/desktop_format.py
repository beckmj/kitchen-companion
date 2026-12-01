"""Format structured agent responses for the desktop chat."""

from __future__ import annotations

import json
import re
from typing import Any


_FENCED_BLOCK = re.compile(r"```([^\r\n]*)\r?\n(.*?)\r?\n[ \t]*```", re.DOTALL)


def _label(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def _scalar(value: Any) -> str:
    if value is None:
        return "Not provided"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def _format_mapping(value: dict, indent: int) -> list[str]:
    lines = []
    prefix = " " * indent
    for key, item in value.items():
        label = _label(key)
        if key == "prep_time_minutes" and isinstance(item, (int, float)) and not isinstance(item, bool):
            unit = "minute" if item == 1 else "minutes"
            lines.append(f"{prefix}Prep time: {item} {unit}")
        elif isinstance(item, dict):
            lines.append(f"{prefix}{label}:")
            lines.extend(_format_mapping(item, indent + 2) if item else [f"{prefix}  None"])
        elif isinstance(item, list):
            lines.append(f"{prefix}{label}:")
            lines.extend(_format_list(item, indent + 2, key))
        else:
            lines.append(f"{prefix}{label}: {_scalar(item)}")
    return lines


def _format_list(items: list, indent: int, field: str = "") -> list[str]:
    prefix = " " * indent
    if not items:
        return [f"{prefix}None"]

    lines = []
    for item in items:
        if isinstance(item, dict):
            if field == "recipes":
                day = item.get("day_of_week")
                name = item.get("recipe_name")
                if isinstance(day, str) and day and isinstance(name, str) and name:
                    lines.append(f"{prefix}• {day} — {name}")
                    details = {key: value for key, value in item.items()
                               if key not in {"day_of_week", "recipe_name"}}
                    lines.extend(_format_mapping(details, indent + 2))
                    continue
            if field == "ingredients" and isinstance(item.get("name"), str):
                parts = [_scalar(item[key]) for key in ("quantity", "unit", "name")
                         if key in item and item[key] not in (None, "")]
                lines.append(f"{prefix}• {' '.join(parts)}")
                details = {key: value for key, value in item.items()
                           if key not in {"quantity", "unit", "name"}}
                lines.extend(_format_mapping(details, indent + 2))
                continue
            if field == "nextovers":
                ingredient = item.get("ingredient")
                days = item.get("used_in_days")
                if (isinstance(ingredient, str) and ingredient
                        and isinstance(days, list) and days
                        and all(isinstance(day, str) and day for day in days)):
                    lines.append(f"{prefix}• {ingredient} — {', '.join(days)}")
                    details = {key: value for key, value in item.items()
                               if key not in {"ingredient", "used_in_days"}}
                    lines.extend(_format_mapping(details, indent + 2))
                    continue
            lines.append(f"{prefix}•")
            lines.extend(_format_mapping(item, indent + 2) if item else [f"{prefix}  None"])
        elif isinstance(item, list):
            lines.append(f"{prefix}•")
            lines.extend(_format_list(item, indent + 2))
        else:
            lines.append(f"{prefix}• {_scalar(item)}")
    return lines


def _format_json(text: str) -> str | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(value, dict):
        return "\n".join(_format_mapping(value, 0)) if value else "None"
    if isinstance(value, list):
        return "\n".join(_format_list(value, 0))
    return None


def _json_end(text: str, start: int) -> int | None:
    stack = []
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            stack.append(char)
        elif char in "]}":
            if not stack or stack.pop() != {"]": "[", "}": "{"}[char]:
                return None
            if not stack:
                return index + 1
    return None


def _format_unfenced(text: str) -> str:
    parts = []
    cursor = 0
    while cursor < len(text):
        match = re.search(r"[\[{]", text[cursor:])
        if not match:
            parts.append(text[cursor:])
            break
        start = cursor + match.start()
        parts.append(text[cursor:start])
        end = _json_end(text, start)
        if end is None:
            parts.append(text[start:])
            break
        original = text[start:end]
        formatted = _format_json(original)
        if formatted is None:
            parts.append(original)
        else:
            if start > 0 and text[start - 1] != "\n":
                parts.append("\n")
            parts.append(formatted)
            if end < len(text) and text[end] != "\n":
                parts.append("\n")
        cursor = end
    return "".join(parts)


def format_agent_response(response: str) -> str:
    """Make JSON objects and arrays readable without altering surrounding prose."""
    parts = []
    cursor = 0
    for match in _FENCED_BLOCK.finditer(response):
        parts.append(_format_unfenced(response[cursor:match.start()]))
        language = match.group(1).strip().lower()
        formatted = _format_json(match.group(2)) if language in {"", "json"} else None
        parts.append(formatted if formatted is not None else match.group(0))
        cursor = match.end()
    parts.append(_format_unfenced(response[cursor:]))
    return "".join(parts)
