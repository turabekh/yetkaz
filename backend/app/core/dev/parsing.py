import json
import re
from datetime import UTC, datetime
from typing import Any

from app.core.dev.entities import ChecklistItem, InboxQuestion, KitEntry, NoteSection

QUESTION_HEADING = re.compile(r"^## (Q-\d+)\s*(.*)$", re.M)
FEATURE_ID = re.compile(r"\bF-\d+\b")
CHECKBOX = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.*\S)\s*$")
PENDING_ANSWER = "**Answer:** _pending_"


def load_json(text: str) -> Any:
    return json.loads(text)


def load_jsonl(text: str) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    bad = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def sections(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    title: str | None = None
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if title is not None:
                found.append((title, "\n".join(body)))
            title, body = line[3:].strip(), []
        elif title is not None:
            body.append(line)
    if title is not None:
        found.append((title, "\n".join(body)))
    return found


def section_body(text: str, title: str) -> str | None:
    for name, body in sections(text):
        if name.lower() == title.lower():
            return body
    return None


def bullet_sections(text: str) -> list[NoteSection]:
    result = []
    for title, body in sections(text):
        items: list[str] = []
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith(("- ", "* ")):
                items.append(stripped[2:].strip())
            elif stripped and items and line.startswith((" ", "\t")):
                items[-1] = f"{items[-1]} {stripped}"
        result.append(NoteSection(title, items))
    return result


def checklist(body: str) -> list[ChecklistItem]:
    items = []
    for line in body.splitlines():
        match = CHECKBOX.match(line)
        if match:
            items.append(ChecklistItem(match.group(2), match.group(1) != " "))
    return items


def open_questions(text: str) -> list[InboxQuestion]:
    result = []
    for title, body in sections(text):
        match = re.match(r"(Q-\d+)\s*(.*)$", title)
        if not match or PENDING_ANSWER not in body:
            continue
        rest = match.group(2).strip()
        feature = FEATURE_ID.search(rest)
        question = body.split("**Answer:**", 1)[0].strip()
        result.append(
            InboxQuestion(match.group(1), rest, feature.group(0) if feature else None, question)
        )
    return result


def frontmatter(name: str, text: str) -> KitEntry:
    fields: dict[str, str] = {}
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            key, sep, value = line.partition(":")
            if sep and not line.startswith((" ", "\t")):
                fields[key.strip()] = value.strip().strip("\"'")
    return KitEntry(fields.get("name") or name, fields.get("description", ""))


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def epoch_time(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def whole(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def bullets(text: str) -> list[str]:
    return [line[2:].strip() for line in text.splitlines() if line.startswith(("- ", "* "))]
