from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.clock import Clock
from app.core.dev.entities import (
    AdapterInUse,
    AgentRun,
    AgentTotals,
    BlockedFeature,
    ChecklistItem,
    CurrentFeature,
    DevHealth,
    DevSummary,
    FinishedFeature,
    InboxQuestion,
    PhaseProgress,
    SecretState,
    VerifyResult,
)
from app.core.dev.errors import KitFileTooLarge
from app.core.dev.parsing import (
    bullet_sections,
    bullets,
    checklist,
    epoch_time,
    frontmatter,
    load_json,
    load_jsonl,
    open_questions,
    parse_time,
    section_body,
    whole,
)
from app.core.dev.ports import HealthProbe, KitFiles
from app.core.jobs.service import worker_status
from app.core.settings.entities import SettingDef
from app.core.settings.ports import EnvironmentSource
from app.core.settings.registry import REGISTRY

FEATURES = "docs/features.json"
AGENTS_LOG = ".claude/state/agents.jsonl"
VERIFY = ".claude/state/verify.json"
HISTORY = ".claude/state/history.jsonl"
INBOX = "docs/INBOX.md"
HANDOFF = "docs/HANDOFF.md"
LEARNINGS = "docs/kit/LEARNINGS.md"
CHANGELOG = "docs/kit/CHANGELOG.md"
KIT_CONFIG = ".claude/kit-config.json"
AGENTS_DIR = ".claude/agents"
SKILLS_DIR = ".claude/skills"
DEFAULT_HARD_SECONDS = 900
DEFAULT_LOST_GRACE_SECONDS = 180
RECENT_RUNS = 50
STATUSES = ("done", "in_progress", "blocked", "todo")


def text(value: Any) -> str:
    return value if isinstance(value, str) else ""


@dataclass
class DevService:
    files: KitFiles
    clock: Clock
    environment: EnvironmentSource
    adapters: dict[str, str] = field(default_factory=dict)
    secret_states: dict[str, Callable[[str], str]] = field(default_factory=dict)
    registry: dict[str, SettingDef] = field(default_factory=lambda: REGISTRY)

    def summary(self) -> DevSummary:
        result = DevSummary()
        self.guard(result, KIT_CONFIG, lambda: self.kit(result))
        self.guard(result, INBOX, lambda: self.inbox(result))
        self.guard(result, FEATURES, lambda: self.progress(result))
        self.guard(result, HISTORY, lambda: self.history(result))
        self.guard(result, AGENTS_LOG, lambda: self.runs(result))
        self.guard(result, VERIFY, lambda: self.verify(result))
        self.guard(result, LEARNINGS, lambda: self.notes(result))
        return result

    def guard(self, result: DevSummary, name: str, build: Callable[[], None]) -> None:
        try:
            build()
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            result.problems.append(f"{name}: could not be read ({type(error).__name__})")

    def read(self, result: DevSummary, relative: str, required: bool = True) -> str | None:
        try:
            content = self.files.read(relative)
        except KitFileTooLarge:
            result.problems.append(f"{relative}: too large")
            return None
        if content is None and required:
            result.problems.append(f"{relative}: missing")
        return content

    def kit(self, result: DevSummary) -> None:
        raw = self.read(result, KIT_CONFIG)
        if raw is not None:
            config = load_json(raw)
            if not isinstance(config, dict):
                raise TypeError
            result.config = config
        result.agents = [frontmatter(n, t) for n, t in self.files.listing(AGENTS_DIR, "*.md")]
        result.skills = [
            frontmatter(n.split("/", 1)[0], t)
            for n, t in self.files.listing(SKILLS_DIR, "*/SKILL.md")
        ]

    def inbox(self, result: DevSummary) -> None:
        raw = self.read(result, INBOX)
        if raw is not None:
            result.questions = open_questions(raw)

    def progress(self, result: DevSummary) -> None:
        raw = self.read(result, FEATURES)
        if raw is None:
            return
        data = load_json(raw)
        features = [f for f in data.get("features", []) if isinstance(f, dict)]
        names = {
            p.get("id"): text(p.get("name")) for p in data.get("phases", []) if isinstance(p, dict)
        }
        phase_ids = sorted(
            {*names.keys(), *(f.get("phase") for f in features)} - {None},
            key=lambda v: (not isinstance(v, int), str(v) if not isinstance(v, int) else v),
        )
        for phase in phase_ids:
            members = [f for f in features if f.get("phase") == phase]
            counts = {s: sum(1 for f in members if f.get("status") == s) for s in STATUSES}
            result.phases.append(
                PhaseProgress(
                    phase if isinstance(phase, int) else -1,
                    names.get(phase, ""),
                    len(members),
                    counts["done"],
                    counts["in_progress"],
                    counts["blocked"],
                    len(members) - counts["done"] - counts["in_progress"] - counts["blocked"],
                )
            )
        result.total = len(features)
        result.done = sum(1 for f in features if f.get("status") == "done")
        current = next((f for f in features if f.get("status") == "in_progress"), None)
        if current is not None:
            self.guard(result, HANDOFF, lambda: self.current(result, current))
        by_feature: dict[str, list[InboxQuestion]] = {}
        for question in result.questions:
            by_feature.setdefault(question.feature_id or "", []).append(question)
        result.blocked = [
            BlockedFeature(
                text(f.get("id")),
                text(f.get("title")),
                whole(f.get("phase")),
                text(f.get("blocked_at")) or None,
                by_feature.get(text(f.get("id")), []),
            )
            for f in features
            if f.get("status") == "blocked"
        ]

    def current(self, result: DevSummary, feature: dict[str, Any]) -> None:
        acceptance = [str(line) for line in feature.get("acceptance", [])]
        handoff = self.read(result, HANDOFF) or ""
        ticked = checklist(section_body(handoff, "Acceptance") or "")
        state = {item.text.strip(): item.done for item in ticked}
        items = [
            ChecklistItem(line, state.get(line.strip(), False))
            for line in acceptance
            if line.strip()
        ]
        result.current = CurrentFeature(
            text(feature.get("id")),
            text(feature.get("title")),
            whole(feature.get("phase")),
            text(feature.get("started_at")) or None,
            items,
            (section_body(handoff, "Next step") or "").strip(),
        )

    def history(self, result: DevSummary) -> None:
        raw = self.read(result, HISTORY)
        if raw is None:
            return
        rows, bad = load_jsonl(raw)
        if bad:
            result.problems.append(f"{HISTORY}: {bad} unreadable lines skipped")
        finished = []
        for row in rows:
            started, ended = parse_time(row.get("started_at")), parse_time(row.get("finished_at"))
            duration = int((ended - started).total_seconds()) if started and ended else None
            finished.append(
                FinishedFeature(
                    text(row.get("id")),
                    text(row.get("title")),
                    text(row.get("started_at")) or None,
                    text(row.get("finished_at")) or None,
                    duration,
                    text(row.get("commit")) or None,
                )
            )
        result.history = list(reversed(finished))

    def hard_seconds(self, result: DevSummary) -> int:
        value = whole(result.config.get("subagent_hard_seconds"))
        return value if value else DEFAULT_HARD_SECONDS

    def lost_after(self, result: DevSummary) -> int:
        grace = whole(result.config.get("lost_grace_seconds"))
        if grace is None:
            grace = DEFAULT_LOST_GRACE_SECONDS
        return self.hard_seconds(result) + grace

    def runs(self, result: DevSummary) -> None:
        raw = self.read(result, AGENTS_LOG)
        if raw is None:
            return
        rows, bad = load_jsonl(raw)
        if bad:
            result.problems.append(f"{AGENTS_LOG}: {bad} unreadable lines skipped")
        hard = self.hard_seconds(result)
        lost_after = self.lost_after(result)
        now = self.clock.now()
        starts: dict[str, dict[str, Any]] = {}
        ends: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for row in rows:
            run_id = text(row.get("id"))
            if not run_id:
                continue
            if row.get("ev") == "start":
                if run_id not in starts:
                    order.append(run_id)
                starts[run_id] = row
            elif row.get("ev") in ("stop", "lost"):
                if run_id not in starts and run_id not in ends:
                    order.append(run_id)
                ends[run_id] = row
        runs = []
        for run_id in order:
            start, end = starts.get(run_id, {}), ends.get(run_id)
            started = epoch_time(start.get("t"))
            kind = text((end or start).get("type")) or text(start.get("type")) or "unknown"
            if end is None:
                secs = int((now - started).total_seconds()) if started else None
                outcome = "lost" if secs is not None and secs > lost_after else "running"
                runs.append(AgentRun(run_id, kind, started, secs, None, outcome))
                continue
            secs = whole(end.get("secs"))
            if secs is None and started and epoch_time(end.get("t")):
                secs = int((epoch_time(end.get("t")) - started).total_seconds())
            if end.get("ev") == "lost":
                outcome = "lost"
            else:
                outcome = "cut_off" if secs is not None and secs >= hard else "stopped"
            runs.append(AgentRun(run_id, kind, started, secs, whole(end.get("calls")), outcome))
        totals: dict[str, dict[str, int]] = {}
        for run in runs:
            entry = totals.setdefault(
                run.type, {"runs": 0, "secs": 0, "calls": 0, "cut_off": 0, "lost": 0, "running": 0}
            )
            entry["runs"] += 1
            entry["secs"] += run.secs or 0
            entry["calls"] += run.calls or 0
            if run.outcome in ("cut_off", "lost", "running"):
                entry[run.outcome] += 1
        result.totals = [AgentTotals(kind, **values) for kind, values in sorted(totals.items())]
        result.runs = list(reversed(runs))[:RECENT_RUNS]

    def verify(self, result: DevSummary) -> None:
        raw = self.read(result, VERIFY, required=False)
        if raw is None:
            return
        data = load_json(raw)
        at = parse_time(data.get("at"))
        age = int((self.clock.now() - at).total_seconds()) if at else None
        result.verify = VerifyResult(data.get("ok") is True, text(data.get("at")) or None, age)

    def notes(self, result: DevSummary) -> None:
        raw = self.read(result, LEARNINGS)
        if raw is not None:
            result.learnings = bullet_sections(raw)
        changelog = self.read(result, CHANGELOG, required=False)
        if changelog is not None:
            result.changelog = bullets(changelog)

    def secret_state(self, definition: SettingDef) -> SecretState:
        raw = (self.environment.read(definition.env_var or "") or "").strip()
        check = self.secret_states.get(definition.key)
        state = check(raw) if check else ("set" if raw else "missing")
        return SecretState(
            definition.key, definition.label, definition.env_var or "", bool(raw), state
        )

    def secrets(self) -> list[SecretState]:
        return [self.secret_state(d) for d in self.registry.values() if d.secret]

    async def health(self, probe: HealthProbe, app_env: str) -> DevHealth:
        heartbeat = await probe.worker()
        return DevHealth(
            app_env=app_env,
            database=await probe.database(),
            worker_status=worker_status(heartbeat, self.clock.now()),
            worker_last_seen=heartbeat.last_seen if heartbeat else None,
            queue_depth=await probe.queue_depth(),
            adapters=[AdapterInUse(p, a) for p, a in sorted(self.adapters.items())],
            secrets=self.secrets(),
        )
