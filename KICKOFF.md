# Kickoff

Paste everything below the line as the first message in Claude Code, started from the repo root on branch `dev`.

---

You are starting the Yetkaz build. Follow `CLAUDE.md`.

1. Run `python3 scripts/kit.py check` and `python3 scripts/kit.py status`. Fix nothing in the kit; if `check` fails, report it in `docs/INBOX.md` and stop.
2. Run `make up` and confirm the three containers are running. If Docker is not running, write that in `docs/INBOX.md` and stop.
3. Run `/next`. The first feature is F-001 (toolchain proof). Finish it completely, including the reviewer step, before anything else.
4. Keep running `/next` until phase 0 is done or the session budget ends. Do not skip ahead to a later phase.

Reminders:

- Never ask me a question in chat. Use `docs/DECISIONS.md`, or `kit.py block` and move on.
- Scaffold by writing files by hand. The interactive scaffolding CLIs (`npm init quasar`, `quasar create`) hang in a non-interactive shell.
- Run the reviewer in the foreground and wait for its reply before `kit.py done`.
- When phase 0 is done, the admin dev page at `http://localhost:9042/admin/dev` must show this build's own progress. Check it with the verifier before closing F-013.
