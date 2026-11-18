---
name: retro
description: Short retrospective on the last few features that turns repeated problems into kit improvements. Use after every fifth finished feature, after a parked feature, or on /retro.
disable-model-invocation: true
---

# Retro

Budget: ten minutes. No product code changes.

1. Gather: `python3 scripts/kit.py agents -n 40`, `git log --oneline -12`, `docs/kit/LEARNINGS.md`, any new files in `docs/kit/parked/`.
2. Answer in a scratch list:
   - Which step took longest, and was it avoidable?
   - Which failure happened more than once?
   - Did any subagent hit the time limit or get lost? On what kind of task?
   - Did the reviewer or verifier catch something a builder should have known? What instruction was missing?
   - Did any instruction get ignored? Is it unclear, or in the wrong file?
3. For each real pattern (seen at least twice), pick one action:
   - a learning: `python3 scripts/kit.py learn "<area>" "<line>"`
   - a kit change: delegate to `kit-keeper` with the evidence
   - a proposal for a protected file: add it to `docs/INBOX.md` under "Kit proposal"
4. If features are being sized too large (builders regularly cut off), note in INBOX which upcoming features should be split and how. Do not edit `features.json`.
5. Report in five lines what changed.

No pattern, no change. A retro that changes nothing is a valid result.
