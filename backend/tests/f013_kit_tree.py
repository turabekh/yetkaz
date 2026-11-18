import json
from pathlib import Path

AT = 1767258000.0
FEATURES = {
    "version": 1,
    "phases": [{"id": 0, "name": "Foundation"}, {"id": 1, "name": "Catalog"}],
    "features": [
        {"id": "F-001", "phase": 0, "title": "One", "status": "done", "acceptance": ["a"]},
        {
            "id": "F-002",
            "phase": 0,
            "title": "Two",
            "status": "in_progress",
            "started_at": "2026-01-01T08:00:00Z",
            "acceptance": ["First line", "Second line"],
        },
        {
            "id": "F-003",
            "phase": 1,
            "title": "Three",
            "status": "blocked",
            "blocked_at": "2026-01-01T07:00:00Z",
        },
        {"id": "F-004", "phase": 1, "title": "Four", "status": "todo"},
    ],
}
AGENTS = [
    {"ev": "start", "id": "a1", "type": "backend-builder", "t": AT - 3000},
    {"ev": "stop", "id": "a1", "type": "backend-builder", "t": AT - 2800, "secs": 200, "calls": 9},
    {"ev": "start", "id": "a2", "type": "backend-builder", "t": AT - 2500},
    {"ev": "stop", "id": "a2", "type": "backend-builder", "t": AT - 1500, "secs": 950, "calls": 40},
    {"ev": "start", "id": "a3", "type": "reviewer", "t": AT - 1400},
    {"ev": "lost", "id": "a3", "type": "reviewer", "t": AT - 200},
    {"ev": "start", "id": "a4", "type": "frontend-builder", "t": AT - 60},
]
INBOX = """# Inbox

Intro.

## Q-1 F-009 Old (2025-12-01)

Answered already.

**Answer:** yes

## Q-2 F-003 Three (2026-01-01)

Which payment provider first?

No code was parked.

**Answer:** _pending_
"""
HANDOFF = """# Handoff: F-002 Two

## Acceptance

- [x] First line
- [ ] Second line

## Next step

Write the router.
"""
LEARNINGS = """# Learnings

## backend

- Run ruff.
- Lock rows
  in order.

## frontend

- Bind 0.0.0.0.
"""
CHANGELOG = "# Kit changelog\n\n- 2026-01-01: Kit created.\n"
CONFIG = {"subagent_hard_seconds": 900, "lost_grace_seconds": 180}
HISTORY = [
    {
        "id": "F-001",
        "title": "One",
        "started_at": "2026-01-01T06:00:00Z",
        "finished_at": "2026-01-01T06:30:00Z",
        "commit": "abc1234",
    }
]
AGENT_MD = (
    "---\nname: backend-builder\ndescription: Builds backend slices.\ntools: Read\n---\n\nBody\n"
)
SKILL_MD = "---\nname: testing\ndescription: How to test.\n---\n\n# Testing\n"


def jsonl(rows) -> str:
    return "".join(json.dumps(r) + "\n" for r in rows)


def files() -> dict[str, str]:
    return {
        "docs/features.json": json.dumps(FEATURES),
        ".claude/state/agents.jsonl": jsonl(AGENTS),
        ".claude/state/verify.json": json.dumps({"ok": True, "at": "2026-01-01T08:50:00Z"}),
        ".claude/state/history.jsonl": jsonl(HISTORY),
        "docs/INBOX.md": INBOX,
        "docs/HANDOFF.md": HANDOFF,
        "docs/kit/LEARNINGS.md": LEARNINGS,
        "docs/kit/CHANGELOG.md": CHANGELOG,
        ".claude/kit-config.json": json.dumps(CONFIG),
        ".claude/agents/backend-builder.md": AGENT_MD,
        ".claude/skills/testing/SKILL.md": SKILL_MD,
    }


def write_tree(root: Path, overrides: dict[str, str | None] | None = None) -> Path:
    content = {**files(), **(overrides or {})}
    for relative, text in content.items():
        if text is None:
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root
