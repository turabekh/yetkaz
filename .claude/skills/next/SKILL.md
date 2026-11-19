---
name: next
description: Build the next feature in the backlog from plan to commit. Use when asked to continue the build, run /next, or work on a feature id.
disable-model-invocation: true
argument-hint: "[feature-id]"
---

# Build one feature

Do these steps in order for exactly one feature. Do not start a second feature in the same pass.

1. **Pick.** `python3 scripts/kit.py next --json` (or use `$ARGUMENTS` if a feature id was given). If a feature is already in progress, that is the one: read `docs/HANDOFF.md` and continue from "Next step".
2. **Start.** `python3 scripts/kit.py start F-xxx`. This writes a fresh `docs/HANDOFF.md`.
3. **Read.** The feature's `refs` in PRD, ARCHITECTURE, DESIGN, VOICE and DECISIONS. Nothing else.
4. **Plan.** Write the plan in HANDOFF under "Plan": the slices in build order (usually backend, then bot, then frontend), the files each will touch, the tests that prove each acceptance line, and any decision you are taking. For each screen, list the response fields it displays or validates with (names, units, step/is_weighed, counts) inside the backend slice so the backend builder returns them, and name the endpoint it calls and check that endpoint's role gate admits every role that uses the screen. If the feature touches backend core, bot and frontend, split it into at least three delegated parts (core+API, bot/Telegram, frontend), each with its own Next step. Keep it under 30 lines. If a needed answer is missing from DECISIONS and a wrong guess would be costly, run `python3 scripts/kit.py block F-xxx "question"` and stop.
5. **Build.** For each slice, delegate to the agent named in the feature's `agents` list (`backend-builder`, `frontend-builder`, `bot-builder`) with the feature id and that slice. One subagent at a time, in the foreground. If `agents` is `main`, do the work yourself.
   - When a builder returns, read HANDOFF. If it was cut off or left work, finish that work yourself from HANDOFF. Do not send the same task again.
6. **Record decisions.** For each item under "Decisions taken" in HANDOFF: `python3 scripts/kit.py decide "..."`.
7. **Verify.** `make verify`. Fix what fails and run it again. The same failure three times means change approach or park the feature.
8. **Check.** Run `verifier` with the feature id, in the foreground. Fix anything NOT PROVEN.
9. **Review.** Run `reviewer` with the feature id, in the foreground, and wait for its reply. Fix every blocker and every should-fix that takes under ten minutes. Run `make verify` again after any change.
10. **Done.** `python3 scripts/kit.py done F-xxx`. It refuses if verify is stale or red.
11. **Learn.** If something cost more than ten minutes and would again, `python3 scripts/kit.py learn "<area>" "<one line>"`.
12. **Report.** Two lines: the feature finished and what comes next. Then stop.

After every fifth finished feature, run the `retro` skill before the next one.
