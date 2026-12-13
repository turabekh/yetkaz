# Learnings

Traps already hit, on this project or on the earlier kits it descends from (Jonli, Crucible, the Oct 2026 pack). Read the section for your area before you start. Add with `python3 scripts/kit.py learn "<area>" "<one line>"`.

## kit

- The reviewer must run in the foreground and its reply must be read before `kit.py done`. On an earlier build it ran in the background and the feature was closed before the review came back. Background tasks are now disabled in settings.
- A subagent that hits `maxTurns` before the 15-minute clock leaves no stop event. `kit.py status` reports it as lost; finish from `docs/HANDOFF.md`, do not resend the task.
- A reviewer that answers with zero tool calls has reviewed nothing. The stop hook bounces it once; if it happens twice, review the diff yourself.
- macOS has no GNU `timeout`. Use `python3 scripts/kit.py timed <seconds> -- <command>`.
- In bypass-permissions mode the allow and deny lists in settings are skipped; only the hooks protect the repo.
- Features that wait for a key stall an unattended run. Build against the fake adapter and add a row to `docs/LIVE_CHECKS.md` instead of blocking.
- The guard hook rejects any Bash command containing a host 'python3 -' invocation, even a no-op; only scripts/kit.py and scripts/comment_scan.py may run on the host. (2026-11-18)
- make verify now takes ~5 minutes (2000+ backend tests); subagents must not run it inside a tight budget — run the feature's test files and lint, and leave the full verify to the main loop. (2026-11-18)
- make verify now takes ~7-9 minutes; run it with nohup in the background and poll its log, and after any killed run check docker compose top py for leftover pytest processes — two suites on one test DB make both crawl. (2026-11-20)

## docker

- Images must build before the project files exist. Dockerfiles here install only the toolchain; dependencies are installed at container start into named volumes (`/venv`, `/web/node_modules`).
- If Docker Desktop is not running, every `make` target fails with a socket error. That is a human problem: write it in INBOX and stop.
- After changing `pyproject.toml` or `package.json`, restart the container (`make restart`) so the entry script syncs dependencies.
- Smoke-test docker-compose.prod.yml locally with --env-file /dev/null, SITE_ADDRESS=localhost, HTTP_PORT=8080, HTTPS_PORT=8443 and throwaway secrets (curl -k against https://localhost:8443), never with the real .env: a real bot token would re-point the live webhook. Tear down with down -v and delete ./backups. (2026-12-13)

## backend

- Run `ruff check` and `ruff format --check` before calling a step finished; an earlier kit shipped six lint errors because only pytest was run.
- Alembic's default template adds a docstring and comments. Replace `script.py.mako` with a comment-free template in F-004; `migrations/versions` is skipped by the comment guard but new templates are not.
- Seed passwords must meet the password rule (12 characters) or `make seed` fails late.
- Lock stock level rows in product-id order to avoid deadlocks between concurrent posts.
- FastAPI yield dependencies default to scope='request' (teardown after response is sent); DB sessions must use DbSession with scope='function' or a failed commit returns 200. (2026-11-18)
- Tests that swap app.state.unit_of_work for a flush-only fake cannot prove commit/rollback behaviour; add one test through the real unit_of_work_factory for any feature that depends on it. (2026-11-18)
- Every date filter or day boundary uses Asia/Tashkent (D-42) via app.core.timezone.STORE_TIME_ZONE; UTC days shift results by 5 hours. (2026-11-18)
- Starlette spools whole multipart file parts to disk with no cap before the handler runs; upload limits must be enforced in an ASGI middleware (Content-Length + counting receive), not by file.read(N). (2026-11-18)
- InventoryService.post writes no audit rows (A-89), so every document that posts movements (receipts, write-offs, quick sell, stocktake, picking) must write its own audit row; reservations are keyed by (ref_type, ref_id, product_id), so orders should reserve per order item or sum lines per product. (2026-11-18)
- Any future CSV export must prefix cells starting with = + - @ with a quote to prevent CSV injection; imported names are stored as written. (2026-11-18)
- Never SELECT ... FOR UPDATE the stores row (or any FK parent) to serialise work: every tenant insert takes FOR KEY SHARE on it, so it deadlocks with stock posts. Use pg_advisory_xact_lock per store/purpose or FOR NO KEY UPDATE. (2026-11-18)
- make verify tests run on their own DB, so a new migration can be green while the dev DB is behind; run make migrate after adding one, or live checks on :9042 return 500. (2026-11-18)
- Python logging filters on a logger don't apply to records propagated from child loggers; attach redaction filters to handlers (and make sure the root logger has one under uvicorn's default config). (2026-11-18)

## frontend

- `npm init quasar` and `quasar create` are interactive and hang. Write `package.json`, `quasar.config.ts`, `tsconfig.json`, `index.html` and `src/` by hand.
- The dev server must bind `0.0.0.0` and port 9042, and proxy `/api` to `API_PROXY_TARGET`.
- Uzbek uses the modifier letter ʻ in oʻ and gʻ, but people type ' or ‘ or nothing. Normalise all of them before search and matching.
- Vitest component tests that mount Quasar need resolve.alias quasar -> its browser ESM build in vitest.config.ts; the default resolution loads the server build and crashes. (2026-11-18)
- Touch fires pointerup, pointerleave, then click: long-press logic must not reset its 'repeated' flag on pointerleave after pointerup, or the trailing click adds an extra step. (2026-11-18)
- A one-way :checked binding is not reset by Vue when the request fails and the prop is unchanged; resync the input from props after a failed toggle and test input.element.checked. (2026-11-18)
- A component with its own <form> rendered inside another form submits the outer form too (submit bubbles; .prevent does not stop it); scanner/search boxes inside forms use @keydown.enter.prevent and type=button. (2026-11-18)
- Camera/media readers need a stopped flag checked after every await in start(); otherwise Stop or unmount during a pending getUserMedia leaves the camera on. (2026-11-18)
- A global request queue needs a client-side timeout (AbortController) or one hung request blocks every later write; AbortSignal.timeout isn't driven by vitest fake timers, use AbortController + setTimeout. (2026-11-18)
- Browser alerts: an AudioContext created without a user gesture (e.g. on reload with a remembered preference) starts suspended; resume it in the play call and on the first pointerdown/keydown. Chrome throttles timers in tabs hidden for 5+ minutes to about once a minute, so in-page polling is not a reliable background alert; Telegram is. new Notification() throws on Android Chrome; use the service worker registration. Use a per-item notification tag so repeats make sound. (2026-12-13)
- Quasar gives h1-h6 very tall line-heights (blank gap above page titles); app.scss resets them to 1.25, so set line-height on a heading only when it must differ. Phone screenshots of every page: run a Playwright script in the e2e container with a 360x760 mobile context and view contact sheets. (2026-12-13)

## bot

- Never call the Telegram API in tests. Build updates by hand and assert on the fake Messenger's outbox.
- Callback data is limited to 64 bytes. Store the payload server-side and send a short id.

## e2e

- Pull mcr.microsoft.com/playwright:v1.65.1-noble before the first make e2e (about 2 GB); a foreground pull runs past tool and subagent time limits. (2026-11-18)
- The browser reaches the app as http://web:9042, so the Vite dev server needs allowedHosts ['localhost','web'], and Playwright needs testIdAttribute 'data-test' to match the app's hooks. (2026-11-18)

## testing

- HTTP integration tests share one session that is not rolled back on a handler error, so 'nothing was written after a refusal' must be proven through the real unit_of_work_factory (or by ordering writes so the refusal happens first), not over the test client. (2026-11-18)
- Never pick a store/product with an unscoped SELECT ... LIMIT 1 in tests: committed tests elsewhere in the suite leave rows from other stores, so it passes alone and fails in the full run; use the fixture's store_id. (2026-11-18)
- Worker tests: jobs are claimed oldest-first across all stores, and other committed tests leave queued jobs; make the job under test the oldest (set run_at far in the past) or the worker runs someone else's job. (2026-11-18)
- Timing tests in the full suite run against a bloated test DB under load: ANALYZE the table inside the test after bulk inserts, otherwise p95 can jump 10x (F-205 search 30 ms → 330 ms). (2026-11-19)
- Rows created in one transaction with the app clock share created_at and UUIDv7 ids are random within a millisecond: never assert on the DB order of such rows without an explicit sequence; compare sorted values. (2026-11-20)
- Never start a second make verify/pytest while one may still run: killing the host 'docker compose exec' (or a Bash tool timeout) leaves pytest running inside the py container, and two runs on yetkaz_test give mass UniqueViolation/409 errors. Run verify with nohup in the background and poll; check /proc in the py container for pytest before rerunning. (2026-12-05)

## voice

- Russian inflected product words (моркови 0.75, помидоров 0.7 word_similarity) stay below voice.match_sure 0.80 in production too; learned aliases or a stemming step are the fix, not threshold changes. (2026-11-23)

## verify

- make verify takes ~12 min with e2e; builders cut off at 15 min should each take one narrow slice (port+adapter, jobs, endpoints+cancel) rather than a whole Part A (2026-12-04)
- Never start make verify from a shell that sourced throwaway env (OWNER_PASSWORD, POSTGRES_PASSWORD, SITE_ADDRESS): compose interpolation prefers the shell over .env and the e2e owner login fails with 401. Use a fresh shell. (2026-12-13)

## external docs

- docs.click.uz is client-rendered (fetch returns a shell); Click's own SDKs on github.com/click-llc (raw.githubusercontent) carry the Prepare/Complete contract (2026-12-04)

## payments

- Public payment callbacks: review twice found 500s from header/body parsing (non-ASCII base64, RecursionError) and refund math vs DB CHECKs; test hostile headers/bodies and refunds after staff refunds up front (2026-12-04)
