# Yetkaz — operating manual

Yetkaz ("deliver") is the working name for a store system for one medium-sized shop in Andijon, Uzbekistan: inventory management at the core, with online ordering (Telegram bot, Telegram Mini App, standalone PWA), voice ordering, pick-and-pack, and delivery by own couriers or Yandex. A POS comes later and writes to the same stock ledger.

You are building it with as little human input as possible. The owner of this repo reads `docs/INBOX.md` and the admin dev page, not your chat.

## Read first, every session

1. `python3 scripts/kit.py status` (the session-start hook prints it for you).
2. `docs/HANDOFF.md` if a feature is in progress.
3. The feature's entry in `docs/features.json` and the PRD/ARCHITECTURE sections it names.

Load a skill only when the work needs it. Do not read the whole `docs/` folder up front.

## The loop

One feature at a time, through the `next` skill (`/next`):

plan → build (delegate to a builder subagent) → `make verify` → reviewer subagent (foreground, wait for it) → fix → `make verify` → `python3 scripts/kit.py done F-xxx`.

`make verify` is the only definition of green. `kit.py done` refuses if the last verify is stale or red.

## Hard rules

- **Never ask the human.** Look in `docs/DECISIONS.md`. If the answer is not there and a wrong guess would be expensive to undo, run `python3 scripts/kit.py block F-xxx "question"` and move to the next feature. Otherwise choose the simplest option and record it with `python3 scripts/kit.py decide "..."`.
- **No feature blocks on a secret.** Every external service (Telegram, speech-to-text, LLM, Yandex, Click, Payme) sits behind a port with a fake adapter. Build and test against the fake. Add the real-key check to `docs/LIVE_CHECKS.md`.
- **Docker only.** No host installs, no host `pip`, `npm`, `pytest`, `ruff`. Use `make <target>` or `docker compose exec`.
- **Git.** Work on branch `dev`. Feature work is committed by `kit.py done`. The main agent may commit other work directly and may push `main` and `dev` to `origin`, but only when the human asks for it in the conversation. Subagents never commit or push. Never force-push, never touch remotes, never `--no-verify`.
- **No comments and no docstrings** in code. The only exception is a single line starting `AI-CONTEXT:` where a future agent would otherwise make a wrong change. Names and tests carry the meaning.
- **Tests with every change.** A feature without tests for its acceptance lines is not done.
- **Layering.** Backend: `core` imports nothing from `infra`, `api`, `bot`. Frontend: `src/core` never imports Quasar or `src/ui`. Lint enforces both; fix the code, never the rule.
- **Protected files.** `.claude/hooks/`, `.claude/settings.json`, `.claude/kit-config.json`, `scripts/kit.py`, `scripts/verify.sh`, `docs/DECISIONS.md` rows that already exist, `.env`. `docs/features.json` changes only through `kit.py`.
- **Subagents.** 10-minute warning, 15-minute hard stop, enforced by hooks. When one is cut off, finish from `docs/HANDOFF.md` yourself; do not resend the same task.
- **Same failure three times** means the approach is wrong. Write what you tried in HANDOFF, pick another approach or park the feature.

## Domain rules that are easy to get wrong

- Money is integer so‘m (`BIGINT`). No floats, no decimals for money.
- Quantities are `NUMERIC(12,3)` because items are sold by piece, kg and litre.
- Stock changes only by inserting a row in `stock_movements`. Never update a quantity directly. `stock_levels` is derived and updated in the same transaction.
- Every tenant table has `store_id`. One store is deployed; no tenant-switching UI.
- A voice order never becomes an order without the customer's confirm tap.
- Customer-facing text is Uzbek (Latin) first, Russian second. No hard-coded strings in components; use the i18n catalogues.
- Admin config, feature flags, audit log, impersonation and the dev page exist from phase 0 and every later feature registers its settings and flags there.

## Where things are

```
docs/PRD.md            what to build and why
docs/ARCHITECTURE.md   layers, data model, state machines, ports
docs/DESIGN.md         look, components, screen specs (+ docs/design/)
docs/VOICE.md          voice pipeline contract and evaluation
docs/DECISIONS.md      answers you use instead of asking
docs/features.json     backlog (kit.py owns it)
docs/INBOX.md          questions for the human
docs/HANDOFF.md        state of the feature in progress
docs/LIVE_CHECKS.md    checks that need real keys
docs/kit/LEARNINGS.md  traps already hit; read the section for your area
```

Ports: Postgres 5442, backend 8042, frontend 9042.
