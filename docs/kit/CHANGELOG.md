# Kit changelog

Changes to agents, skills and kit docs, newest first. The kit-keeper adds a line for every change it makes.

- 2026-11-18: backend-builder.md, frontend-builder.md, skills/next/SKILL.md: stock timeline tests, locking and real-UoW pointers, UI-needed response fields in plan, ordered scan queue. Evidence: F-107/F-108/F-109 missing contract fields (3x), F-106/F-109 stock blockers, F-107/F-109 scan bugs.
- 2026-11-18: Kit created. 69 features, 6 agents, 11 skills, 4 hooks.
- 2026-11-18: .claude/agents/frontend-builder.md: added 4 rules (page mount test for visible acceptance, DESIGN verbatim, no string building, touch event order). Evidence: reviewer caught same classes in F-003 and F-005.
- 2026-11-18: .claude/agents/backend-builder.md, frontend-builder.md: real-UoW commit test, admin input edge validation, failed-request UI state test. Evidence: reviewer findings repeated in F-007/F-009, F-008/F-009, F-007/F-010.
- 2026-11-18: .claude/agents/backend-builder.md, frontend-builder.md: DB constraint behind service checks, pre-parse size limit, form baseline reset after create, no nested form, cancellable async start, tick only proven lines. Evidence: reviewer findings repeated in F-101/F-104 (races), F-102/F-103 (frontend), F-102 (HANDOFF ticks).
- 2026-11-19: backend-builder.md, frontend-builder.md, skills/next/SKILL.md: DECISIONS grep before coding, per-user store reset on session change, unauthenticated endpoint throttle, self-rescheduling job rule, endpoint-role check in plan. Evidence: F-112/F-201 state leaks (2x), F-112 A-95 conflict, F-112 role-gated endpoint (2 retros), F-201 no rate limit, F-111 job scheduling.
- 2026-11-19: frontend-builder.md, backend-builder.md: response sequence tokens and single write queue, singleton ownership handle, artboard deviations in HANDOFF, 401 session_expired instead of guest fallback. Evidence: stale-response bugs in F-204/F-205/F-206 (2 blockers), artboard diffs in F-204/F-206, MainButton hidden once, expired session as guest in F-206.
