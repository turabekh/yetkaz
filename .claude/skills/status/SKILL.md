---
name: status
description: Report where the build stands - progress by phase, the feature in progress, blocked features, open questions, last verify, recent subagent runs. Use when asked for status or /status.
disable-model-invocation: true
---

# Status

Run and summarise, in this order:

1. `python3 scripts/kit.py status`
2. `python3 scripts/kit.py inbox`
3. `python3 scripts/kit.py agents -n 10`
4. `git log --oneline -8`

Then write at most ten lines:

- Progress per phase and overall.
- The feature in progress and its next step from `docs/HANDOFF.md`.
- Blocked features with the question each is waiting on.
- Anything odd: red or stale verify, lost subagents, a builder that keeps hitting the time limit.
- What the human could do to unblock the most work (answer an inbox question, add a key, run a live check).

Do not start building.
