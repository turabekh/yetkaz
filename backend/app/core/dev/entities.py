from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class DatabaseHealth:
    ok: bool
    latency_ms: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class PhaseProgress:
    id: int
    name: str
    total: int
    done: int
    in_progress: int
    blocked: int
    todo: int


@dataclass(frozen=True)
class ChecklistItem:
    text: str
    done: bool


@dataclass(frozen=True)
class CurrentFeature:
    id: str
    title: str
    phase: int | None
    started_at: str | None
    acceptance: list[ChecklistItem]
    next_step: str


@dataclass(frozen=True)
class InboxQuestion:
    id: str
    title: str
    feature_id: str | None
    text: str


@dataclass(frozen=True)
class BlockedFeature:
    id: str
    title: str
    phase: int | None
    blocked_at: str | None
    questions: list[InboxQuestion]


@dataclass(frozen=True)
class FinishedFeature:
    id: str
    title: str
    started_at: str | None
    finished_at: str | None
    duration_secs: int | None
    commit: str | None


@dataclass(frozen=True)
class AgentRun:
    id: str
    type: str
    started_at: datetime | None
    secs: int | None
    calls: int | None
    outcome: str


@dataclass(frozen=True)
class AgentTotals:
    type: str
    runs: int
    secs: int
    calls: int
    cut_off: int
    lost: int
    running: int


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    at: str | None
    age_secs: int | None


@dataclass(frozen=True)
class NoteSection:
    title: str
    items: list[str]


@dataclass(frozen=True)
class KitEntry:
    name: str
    description: str


@dataclass
class DevSummary:
    phases: list[PhaseProgress] = field(default_factory=list)
    total: int = 0
    done: int = 0
    current: CurrentFeature | None = None
    blocked: list[BlockedFeature] = field(default_factory=list)
    questions: list[InboxQuestion] = field(default_factory=list)
    history: list[FinishedFeature] = field(default_factory=list)
    runs: list[AgentRun] = field(default_factory=list)
    totals: list[AgentTotals] = field(default_factory=list)
    verify: VerifyResult | None = None
    learnings: list[NoteSection] = field(default_factory=list)
    changelog: list[str] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    agents: list[KitEntry] = field(default_factory=list)
    skills: list[KitEntry] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SecretState:
    key: str
    label: str
    env_var: str
    is_set: bool
    state: str = "missing"


@dataclass(frozen=True)
class AdapterInUse:
    port: str
    adapter: str


@dataclass(frozen=True)
class DevHealth:
    app_env: str
    database: DatabaseHealth
    worker_status: str
    worker_last_seen: datetime | None
    queue_depth: int | None
    adapters: list[AdapterInUse]
    secrets: list[SecretState]
