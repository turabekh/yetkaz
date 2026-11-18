from pathlib import Path

import pytest

from app.core.clock import FixedClock
from app.core.dev.entities import DatabaseHealth
from app.core.dev.service import DevService
from app.core.settings.fakes import FakeEnvironment
from app.infra.kit import files as kit_files
from app.infra.kit.files import RepoKitFiles
from tests.f013_kit_tree import write_tree


def service(root: Path, env: dict[str, str] | None = None) -> DevService:
    return DevService(
        RepoKitFiles(str(root)),
        FixedClock(),
        FakeEnvironment(env),
        adapters={"clock": "FixedClock"},
    )


@pytest.fixture
def summary(tmp_path):
    return service(write_tree(tmp_path)).summary()


def test_progress_counts_features_per_phase_with_phase_names(summary):
    assert [
        (p.id, p.name, p.total, p.done, p.in_progress, p.blocked, p.todo) for p in summary.phases
    ] == [
        (0, "Foundation", 2, 1, 1, 0, 0),
        (1, "Catalog", 2, 0, 0, 1, 1),
    ]
    assert (summary.total, summary.done, summary.problems) == (4, 1, [])


def test_current_feature_has_handoff_checkbox_states_and_next_step(summary):
    current = summary.current
    assert (current.id, current.title, current.started_at) == (
        "F-002",
        "Two",
        "2026-01-01T08:00:00Z",
    )
    assert [(i.text, i.done) for i in current.acceptance] == [
        ("First line", True),
        ("Second line", False),
    ]
    assert current.next_step == "Write the router."


def test_blocked_features_carry_their_open_inbox_question(summary):
    assert [q.id for q in summary.questions] == ["Q-2"]
    [blocked] = summary.blocked
    assert (blocked.id, blocked.blocked_at) == ("F-003", "2026-01-01T07:00:00Z")
    assert [(q.id, q.feature_id, q.text.splitlines()[0]) for q in blocked.questions] == [
        ("Q-2", "F-003", "Which payment provider first?")
    ]


def test_finished_history_has_duration_and_commit(summary):
    [row] = summary.history
    assert (row.id, row.duration_secs, row.commit) == ("F-001", 1800, "abc1234")


def test_agent_runs_have_duration_calls_and_outcome_newest_first(summary):
    assert [(r.id, r.type, r.secs, r.calls, r.outcome) for r in summary.runs] == [
        ("a4", "frontend-builder", 60, None, "running"),
        ("a3", "reviewer", 1200, None, "lost"),
        ("a2", "backend-builder", 950, 40, "cut_off"),
        ("a1", "backend-builder", 200, 9, "stopped"),
    ]
    totals = {t.type: t for t in summary.totals}
    assert (totals["backend-builder"].runs, totals["backend-builder"].secs) == (2, 1150)
    assert (totals["backend-builder"].calls, totals["backend-builder"].cut_off) == (49, 1)
    assert totals["reviewer"].lost == 1


def test_last_verify_has_result_and_age(summary):
    assert (summary.verify.ok, summary.verify.at, summary.verify.age_secs) == (
        True,
        "2026-01-01T08:50:00Z",
        600,
    )


def test_learnings_changelog_and_kit_config_are_read(summary):
    assert [(s.title, s.items) for s in summary.learnings] == [
        ("backend", ["Run ruff.", "Lock rows in order."]),
        ("frontend", ["Bind 0.0.0.0."]),
    ]
    assert summary.changelog == ["2026-01-01: Kit created."]
    assert summary.config["subagent_hard_seconds"] == 900
    assert [(a.name, a.description) for a in summary.agents] == [
        ("backend-builder", "Builds backend slices.")
    ]
    assert [(s.name, s.description) for s in summary.skills] == [("testing", "How to test.")]


def test_cut_off_threshold_follows_kit_config(tmp_path):
    root = write_tree(tmp_path, {".claude/kit-config.json": '{"subagent_hard_seconds": 100}'})
    outcomes = {r.id: r.outcome for r in service(root).summary().runs}
    assert outcomes["a1"] == "cut_off"


def test_empty_repo_dir_gives_empty_sections_and_problems(tmp_path):
    result = service(tmp_path).summary()
    assert (result.phases, result.current, result.runs, result.history, result.verify) == (
        [],
        None,
        [],
        [],
        None,
    )
    assert "docs/features.json: missing" in result.problems


MALFORMED = [
    ("docs/features.json", "{not json", "docs/features.json"),
    ("docs/features.json", "[1, 2]", "docs/features.json"),
    ("docs/features.json", '{"features": [{"phase": {"x": 1}}, 7]}', "docs/features.json"),
    (".claude/state/verify.json", "nope", ".claude/state/verify.json"),
    (".claude/kit-config.json", '"text"', ".claude/kit-config.json"),
    (
        ".claude/state/agents.jsonl",
        'garbage\n[1]\n{"ev": "stop", "id": "z", "secs": "x"}\n',
        "agents",
    ),
    (".claude/state/history.jsonl", "garbage\n", "history"),
]


@pytest.mark.parametrize(("relative", "content", "problem"), MALFORMED)
def test_malformed_kit_files_are_tolerated_and_reported(tmp_path, relative, content, problem):
    result = service(write_tree(tmp_path, {relative: content})).summary()
    assert any(problem in p for p in result.problems)
    assert result.learnings


def test_handoff_without_checkboxes_lists_feature_acceptance_unticked(tmp_path):
    result = service(write_tree(tmp_path, {"docs/HANDOFF.md": None})).summary()
    assert [(i.text, i.done) for i in result.current.acceptance] == [
        ("First line", False),
        ("Second line", False),
    ]
    assert result.current.next_step == ""


def test_files_outside_repo_dir_and_env_files_are_never_read(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (tmp_path / "outside.md").write_text("secret")
    (root / ".env").write_text("SECRET_KEY=x")
    files = RepoKitFiles(str(root))
    assert files.read("../outside.md") is None
    assert files.read(".env") is None
    assert files.listing("..", "*.md") == []


class FakeProbe:
    async def database(self) -> DatabaseHealth:
        return DatabaseHealth(True, 1.5)

    async def queue_depth(self) -> int | None:
        return None

    async def worker(self):
        return None


async def test_health_lists_adapters_and_which_secrets_are_set_without_values(tmp_path):
    health = await service(tmp_path, {"SECRET_KEY": "s3cr3t"}).health(FakeProbe(), "dev")
    secrets = {s.env_var: s.is_set for s in health.secrets}
    assert secrets["SECRET_KEY"] is True
    assert secrets["CLICK_SECRET_KEY"] is False
    assert "s3cr3t" not in repr(health)
    assert [(a.port, a.adapter) for a in health.adapters] == [("clock", "FixedClock")]
    assert (health.database.ok, health.worker_status, health.queue_depth) == (True, "absent", None)


def test_oversized_jsonl_is_read_from_its_tail_without_the_partial_first_line(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(kit_files, "MAX_FILE_BYTES", 64)
    rows = "".join(f'{{"ev": "start", "id": "r{i}", "t": 1}}\n' for i in range(10))
    (tmp_path / "log.jsonl").write_text(rows)
    content = RepoKitFiles(str(tmp_path)).read("log.jsonl")
    lines = content.splitlines()
    assert lines[-1] == '{"ev": "start", "id": "r9", "t": 1}'
    assert all(line.startswith('{"ev"') for line in lines)
    assert len(content.encode()) <= 64


def test_oversized_non_jsonl_file_is_reported_too_large_not_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(kit_files, "MAX_FILE_BYTES", 64)
    root = write_tree(tmp_path, {"docs/kit/LEARNINGS.md": "## backend\n\n- " + "x" * 100})
    result = service(root).summary()
    assert "docs/kit/LEARNINGS.md: too large" in result.problems
    assert "docs/kit/LEARNINGS.md: missing" not in result.problems
    assert result.learnings == []


def test_symlinked_file_pointing_outside_repo_dir_is_refused(tmp_path):
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (tmp_path / "outside.md").write_text("secret")
    (root / "docs" / "INBOX.md").symlink_to(tmp_path / "outside.md")
    assert RepoKitFiles(str(root)).read("docs/INBOX.md") is None


def test_symlink_to_env_file_is_refused(tmp_path):
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / ".env").write_text("SECRET_KEY=x")
    (root / "docs" / "INBOX.md").symlink_to(root / ".env")
    assert RepoKitFiles(str(root)).read("docs/INBOX.md") is None


def test_linked_skill_directory_pointing_outside_repo_dir_is_not_listed(tmp_path):
    root = tmp_path / "repo"
    (root / ".claude" / "skills").mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "SKILL.md").write_text("---\nname: leak\n---\n")
    (root / ".claude" / "skills" / "leak").symlink_to(elsewhere, target_is_directory=True)
    assert RepoKitFiles(str(root)).listing(".claude/skills", "*/SKILL.md") == []


def test_open_run_older_than_hard_limit_plus_grace_is_lost_not_running(tmp_path):
    config = '{"subagent_hard_seconds": 30, "lost_grace_seconds": 20}'
    root = write_tree(tmp_path, {".claude/kit-config.json": config})
    result = service(root).summary()
    assert {r.id: r.outcome for r in result.runs}["a4"] == "lost"
    assert {t.type: t for t in result.totals}["frontend-builder"].running == 0


def test_open_run_within_hard_limit_plus_grace_is_still_running(tmp_path):
    config = '{"subagent_hard_seconds": 30, "lost_grace_seconds": 40}'
    root = write_tree(tmp_path, {".claude/kit-config.json": config})
    assert {r.id: r.outcome for r in service(root).summary().runs}["a4"] == "running"
