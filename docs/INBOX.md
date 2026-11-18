# Inbox

Questions from the agents to the human. Agents add entries with `python3 scripts/kit.py block F-xxx "question"`. The human answers with `python3 scripts/kit.py unblock F-xxx "answer"`, which puts the feature back in the queue.

## Kit proposal (retro after F-015, 2026-11-18)

Not a blocking question. The subagent hard stop (900 s) is enforced by `.claude/hooks/guard.py` between tool calls, so a single long Bash call is not interrupted: the F-015 frontend-builder ran 2235 s because a ~2 GB `docker pull` hung inside one call. Proposal for the protected hook: when a subagent issues a Bash call, cap its `timeout` to the time left before the hard stop. Until then, builders are told (LEARNINGS e2e) to pull large images in the background.

## Q-1 F-105 CSV import (2026-11-18)

No answer needed. F-105 needs receipt movements for opening stock, which need F-106 (stock ledger, InventoryService.post); features.json lists only F-103 as a dependency. The agent builds F-106 first and then unblocks and resumes F-105 itself.

Work in progress is in `git stash` as `parked:F-105`; notes in `docs/kit/parked/F-105.md`.

**Answer:** Self-resolved by the agent: F-106 (stock ledger) is done, so F-105 can post receipt movements for opening stock through InventoryService.post.
