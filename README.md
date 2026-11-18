# Yetkaz starter pack

A build kit for a store system (inventory, online and voice ordering through Telegram, pick-and-pack, delivery) for a shop in Andijon. It contains the product documents, the design reference, and a Claude Code setup that builds the backlog one feature at a time with very little input from you.

"Yetkaz" is a working name. The store's name, logo and phone are settings.

## What is here

```
CLAUDE.md              rules the main agent always has loaded
KICKOFF.md             first message to paste into Claude Code
docs/PRD.md            what to build
docs/ARCHITECTURE.md   layers, data model, state machines, ports
docs/DESIGN.md         look and screen specs
docs/design/           tokens.css and the screen artboards
docs/VOICE.md          voice ordering contract and evaluation
docs/DECISIONS.md      31 defaults the agents use instead of asking you
docs/features.json     69 features in 5 phases, each with acceptance lines
docs/INBOX.md          questions the agents leave for you
docs/LIVE_CHECKS.md    checks that need real keys
docs/kit/              learnings, kit changelog, parked notes
scripts/kit.py         backlog state: start, done, block, unblock, status, check
scripts/verify.sh      the only definition of green
scripts/autopilot.sh   unattended loop
.claude/settings.json  permissions, env, hooks
.claude/kit-config.json  time limits, protected paths, comment guard
.claude/hooks/         guard, agent events, stop gate, session start
.claude/agents/        backend-builder, frontend-builder, bot-builder, verifier, reviewer, kit-keeper
.claude/skills/        next, status, retro, optimize-agent + 7 domain skills
docker-compose.yml, docker/, Makefile
backend/, frontend/    empty; F-002 and F-003 scaffold them
```

## Start

Docker Desktop must be running. Python 3 and git on the host are the only other requirements.

```bash
mkdir -p ~/projects/yetkaz && cd ~/projects/yetkaz
unzip ~/Downloads/yetkaz-kit.zip && mv yetkaz/* yetkaz/.[!.]* . && rmdir yetkaz
cp .env.example .env            # set SECRET_KEY and OWNER_PASSWORD (12+ characters)
git init -b main && git add -A && git commit -m "chore: agent kit"
git switch -c dev
make kickoff                    # builds images, starts containers, checks the kit
claude                          # then paste KICKOFF.md
```

Build the first two or three features by hand with `/next` and watch. When that is smooth:

```bash
make autopilot N=5              # five features unattended
```

## Watching the build

- **Admin dev page:** `http://localhost:9042/admin/dev` once F-013 is done (16th feature at the latest; it is in phase 0). Progress by phase, the feature in progress, blocked features and their questions, subagent runs, last verify, kit configuration, system health.
- **Admin settings and flags:** `http://localhost:9042/admin/settings` and `/admin/flags` from F-009 and F-010. Every tunable the later features add appears there.
- **Terminal:** `make status`, `python3 scripts/kit.py agents`, `python3 scripts/kit.py inbox`.

## Answering the agents

Agents never ask in chat. When a feature needs you, it is parked and a question appears in `docs/INBOX.md`:

```bash
python3 scripts/kit.py inbox
python3 scripts/kit.py unblock F-208 "Zones: 3 km free above 150 000, 7 km for 10 000 so'm"
```

If you answer the same kind of question twice, add a row to `docs/DECISIONS.md` so they stop asking.

## Keys

Nothing blocks on a key. Each external service has a fake, and `docs/LIVE_CHECKS.md` lists what to try once a key is in `.env`:

| Variable | For | Without it |
|---|---|---|
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | the bot and Mini App | bot service idles; tests use a fake |
| `ELEVENLABS_API_KEY` or `AISHA_API_KEY` | speech-to-text | every voice note goes to the operator queue |
| `ANTHROPIC_API_KEY` | smarter parsing of orders | rule-based parser only |
| `YANDEX_DELIVERY_TOKEN` | Yandex API mode | manual mode with a pasted tracking link |
| `CLICK_*`, `PAYME_*` | online payment | cash and transfer only |

Choose the speech provider by measurement: record 50–100 real voice notes from Andijon customers, add them to `backend/eval/voice/`, and run `make stt-eval`.

## Why it is built this way

| Choice | Reason |
|---|---|
| One feature at a time, `kit.py` owns the backlog | The state of the build is a file you can read, not a chat history |
| `make verify` is the only "green", and `kit.py done` checks its stamp | An agent cannot declare success; the stamp is tied to the exact code |
| Commits only through `kit.py done` and `kit.py block` | One commit per feature, never an unverified one |
| Subagents get 15 minutes and a tool-call cap | A stuck agent costs minutes, not an evening; the main agent finishes from the handoff |
| Reviewer must show evidence, in the foreground | A review with no diff read is bounced by a hook |
| Background tasks off, nesting off | Removes the "closed before the review came back" failure seen on an earlier kit |
| No comments except `AI-CONTEXT:` | Your rule; enforced on write and again in verify |
| Docker only; host tools blocked by a hook | Nothing is installed on your iMac; other projects' ports are avoided (5442, 8042, 9042) |
| Images do not depend on project files | `make up` works before anything is scaffolded |
| Fakes for every external service | The backlog never stalls on a missing key |
| `docs/DECISIONS.md` | Your answers given once, up front |
| Protected kit files | Agents can improve agents and skills (through kit-keeper), not weaken hooks or the verify script |

## Tuning

- `.claude/kit-config.json`: time limits, stop-gate limit, protected paths, blocked host commands, comment guard file types and skipped folders.
- `scripts/kit.py` (top): size limits for agents and skills, cap of 14 skills.
- `MAX_TURNS=300 make autopilot N=5` to change the headless turn limit.

## Notes

- Claude Code changes between versions. The hook inputs, subagent fields and settings used here were checked against the documentation on 18 Nov 2026. `autopilot.sh` uses only `-p`, `--max-turns` and `--output-format`; if a flag is rejected, check `claude --help`.
- In bypass-permissions mode the allow and deny lists in `settings.json` are skipped. The hooks still run.
- The hooks and `kit.py` were tested with simulated input in a scratch repository. The Docker setup was not run here; F-001 exists to prove it on your machine before anything else is built.
- Adapters for ElevenLabs, Aisha, Yandex, Click and Payme are written by the agents from each provider's current documentation at build time; nothing about their endpoints is assumed in this kit.
