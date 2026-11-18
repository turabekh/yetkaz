---
name: optimize-agent
description: Tune one subagent definition from its run history - instructions, preloaded skills, tool list, turn limit. Use on /optimize-agent <name> or when the retro shows one agent repeatedly failing or running out of budget.
disable-model-invocation: true
argument-hint: "<agent-name>"
---

# Optimise one agent

Target: `.claude/agents/$ARGUMENTS.md`.

1. Evidence: `python3 scripts/kit.py agents -n 60` filtered to this agent. Note the share of runs that ended at the time limit, were lost, or used very few tool calls.
2. Read the agent file and the skills it preloads. Read the last two handoffs it wrote (parked notes or `git log -p -3 -- docs/HANDOFF.md`).
3. Diagnose one main cause:
   - reads too much before starting → narrow "Before you write code"
   - task slices too big → tell `next` (via a learning) to split slices for this agent
   - repeats a known mistake → add the rule where it will be read at the right moment, or to the preloaded skill
   - instruction present but ignored → move it higher, shorten it, or make it a check in the verifier
   - turn limit reached before the clock → propose a `maxTurns` change
4. Delegate the edit to `kit-keeper` with the diagnosis and the evidence. One change at a time, so the next retro can tell whether it helped.
5. `python3 scripts/kit.py check`.

Do not add general advice. Every line in an agent file should change what the agent does.
