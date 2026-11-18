# Decisions

Agents use these instead of asking. Each row has the decision, the reason, and what flipping it would touch. Existing rows are edited only by the human. Agents append new rows at the bottom with `python3 scripts/kit.py decide "..."`.

## Product

| ID | Decision | Reason | Flip touches |
|---|---|---|---|
| D-01 | Working name is **Yetkaz**. Store name, logo and phone come from config (`store.name`, `store.logo_url`, `store.phone`). | The friend's store name is not known yet. | Config only |
| D-02 | One deployed store. Every tenant table has `store_id`; no store switcher. | Keeps the door open for more stores without building it. | Auth scope, admin UI |
| D-03 | Range is mixed grocery and household goods. Products can be sold by piece, kg, litre or pack. Expiry tracking is optional per product. | Not confirmed by the owner; this covers both cases. | Nothing if he sells only one kind |
| D-04 | Until the POS exists, in-store sales go through a **Quick sell** screen (barcode scan, quantities, total, cash or card). It is not a fiscal register. | Without it, walk-in sales never reduce stock and online availability is wrong. | Phase 4 POS replaces it |
| D-05 | Online availability shows three states: in stock, low, out. Exact counts are never shown to customers. | Hides small counting errors. | Catalog API |
| D-06 | Payment in v1: cash on delivery, or card-to-card transfer that staff mark as received. Click and Payme are phase 4 behind flags `pay.click`, `pay.payme`. | Launch without merchant contracts. | Checkout, payments |
| D-07 | Orders delivered by Yandex require prepayment (transfer) unless config `delivery.yandex.cod_allowed` is true. | Not confirmed that Yandex couriers collect goods payment in Andijon. | Checkout rule |
| D-08 | Delivery fee: flat fee per zone from config, free above `delivery.free_from`. Zones are circles (centre, radius km) in v1. | Simple to set up from the admin. | Zone model |
| D-09 | Addresses are a map pin (Telegram location or map tap) plus landmark text and phone. Street and house are optional. | Local addresses are informal. | Address form |
| D-10 | Languages: `uz` (Latin, default), `ru`, `en`. Customer and staff screens ship in `uz` and `ru`; `en` is for the admin and dev pages. Uzbek Cyrillic is out of scope. | Covers Andijon customers and the developer. | i18n catalogues |
| D-11 | Substitution policy per order: "call me", "best match", or "do not substitute". Default "call me": the customer gets a Telegram message with approve and reject buttons, 5-minute timer, then the item is dropped. | Matches the Walmart flow without blocking the picker. | Picking, bot |
| D-12 | Weighed items: picker enters the actual weight. Up to +10% over the requested amount is accepted without asking (`picking.overweight_pct`). | Avoids a confirmation for every bag of potatoes. | Picking |
| D-13 | Minimum order total from config `order.min_total`, default 0. | Owner decides later. | Checkout |

## Accounts

| ID | Decision | Reason | Flip touches |
|---|---|---|---|
| D-20 | Customers sign in with Telegram (Mini App init data, or Telegram login on the PWA) or with phone and password. No SMS code, no email. SMS verification is a later flag `auth.sms_otp`. | Lowest friction; SMS costs money. | Auth |
| D-21 | Staff sign in with username and password created by the owner. Roles: owner, admin, operator, picker, courier, cashier. One user can hold several roles. | Small team. | Auth |
| D-22 | Couriers and pickers can link their Telegram account to their staff user so the bot can message them. | Bot is the courier app. | Bot |
| D-23 | Impersonation: owner and admin can view the app as any user. A banner shows it, every request is audit-logged with both ids, and payments and password changes are blocked while impersonating. | Support and testing. | Auth middleware |

## Technology

| ID | Decision | Reason | Flip touches |
|---|---|---|---|
| D-30 | Backend: Python 3.13, FastAPI, SQLAlchemy 2 (async, asyncpg), Alembic, Pydantic v2, uv. Use the latest stable versions at scaffold time and pin them in `uv.lock`. | Owner's stack. | — |
| D-31 | Frontend: one Quasar (Vue 3, TypeScript, Pinia, Vite) app in SPA + PWA mode. Three route groups: `/` customer, `/staff`, `/admin`. The same build runs as the Telegram Mini App. | One codebase for all surfaces. | — |
| D-32 | Database: PostgreSQL 17 with `pg_trgm` and `pgvector` (image `pgvector/pgvector:pg17`). No Redis. | Owner's stack; fewer moving parts. | Jobs |
| D-33 | Background jobs: a `jobs` table polled with `FOR UPDATE SKIP LOCKED` by a worker process. | No Redis. | Worker |
| D-34 | Telegram: aiogram 3. Long polling in dev, webhook in production. One bot serves customers, couriers and staff, by linked role. | One bot to set up. | Bot |
| D-35 | Speech-to-text is a port with adapters `fake`, `elevenlabs`, `aisha`. The active one is config `voice.stt_provider`, default `fake`. With `fake` or with no key, every voice note goes to the operator queue. | Provider must be chosen by test on real Andijon audio (`make stt-eval`). | Config only |
| D-36 | Catalog matching uses trigram search plus learned aliases first, then an LLM port (`fake`, `anthropic`) for what is left. Default `fake`. | Works offline and in tests; LLM improves recall when a key exists. | Config only |
| D-37 | Yandex Delivery has two modes: `manual` (staff book in the Yandex cabinet and paste the tracking link) and `api`. Default `manual`. | API access needs a manager-issued token. | Config only |
| D-38 | Files (product photos, voice notes) are stored on a local volume behind a storage port. S3-compatible storage is a later adapter. | One server to start. | Storage adapter |
| D-39 | Scaffold projects by writing the files by hand, never with interactive CLIs. | They hang in a non-interactive shell. | — |
| D-40 | Secrets come only from `.env`. The admin shows whether each is set, never the value. | Safety. | Config registry |
| D-41 | Production deploy is out of scope for the backlog. The compose file is for development; a deploy guide is the last feature. | Server not chosen. | — |
| D-42 | Timestamps are stored in UTC and shown in `Asia/Tashkent`. | Single time zone. | Formatters |
| D-43 | API errors use one shape: `{code, message, fields?}` with stable `code` strings that the frontend translates. | Three languages. | API, i18n |

## Agent-added

| ID | Decision | Added | Feature |
|---|---|---|---|
| A-01 | The repo had no commits at kickoff; F-001's commit on dev is the first commit and contains the kit itself. | 2026-11-18 | F-001 |
| A-02 | Backend version comes from importlib.metadata of package yetkaz-backend; pyproject version is the single source. | 2026-11-18 | F-002 |
| A-03 | 'Only infra.db imports SQLAlchemy' is approximated by import-linter: core forbids sqlalchemy/fastapi/alembic/asyncpg and api/bot/worker forbid sqlalchemy; other infra adapters are not restricted. | 2026-11-18 | F-002 |
| A-04 | TypeScript pinned ~6.0 because typescript-eslint 8.x supports <6.1; revisit when typescript-eslint supports TS 7. | 2026-11-18 | F-003 |
| A-05 | Frontend versions at scaffold: quasar 2.35, @quasar/app-vite 3.10, vue 3.5, vue-router 5, pinia 4, vue-i18n 11, vitest 5, eslint 10; postinstall runs quasar prepare. | 2026-11-18 | F-003 |
| A-06 | frontend/src/css/tokens.css is a copy of docs/design/tokens.css (docs is not mounted in the web container); scripts/verify.d/tokens-sync.sh fails verify if they differ. | 2026-11-18 | F-003 |
| A-07 | PWA uses GenerateSW; npm run build builds -m pwa; i18n default uz, fallback ru, other catalogues typed as typeof uz so missing keys fail typecheck. | 2026-11-18 | F-003 |
| A-08 | Primary keys are UUIDv7 strings from app.core.ids.new_id; store_id is a UUID FK to stores.id. | 2026-11-18 | F-004 |
| A-09 | DB sessions reach the API through app.state.unit_of_work set in app.main; app.api.deps.get_session never imports infra or sqlalchemy. | 2026-11-18 | F-004 |
| A-10 | Models live in app/infra/db/models.py; Alembic revisions are named <rev>_<what> with rev id = lowercase feature id (f004). | 2026-11-18 | F-004 |
| A-11 | API handlers take the DB session only through app.api.deps.DbSession (Depends scope='function') so commit/rollback finishes before the response is sent. | 2026-11-18 | F-004 |
| A-12 | Manrope is bundled from @fontsource-variable/manrope with an own @font-face named Manrope so tokens.css stays unchanged. | 2026-11-18 | F-005 |
| A-13 | Quantities display with a decimal comma (1,5 kg); English money unit is 'sum'. | 2026-11-18 | F-005 |
| A-14 | QtyStepper: min defaults to step; at min the minus becomes remove; long-press repeats after 450 ms every 120 ms. | 2026-11-18 | F-005 |
| A-15 | MicButton is presentational: props state and elapsedSeconds, emits start/stop/cancel; slide beyond 80 px cancels; keyboard Space/Enter hold, Escape cancels. | 2026-11-18 | F-005 |
| A-16 | AppButton is a native button styled only from tokens, not q-btn. | 2026-11-18 | F-005 |
| A-17 | Uzbek catalogue text uses U+02BB (ʻ) for oʻ/gʻ everywhere, including the money unit soʻm; a test rejects U+2018 or ASCII apostrophes there. Search and matching still normalise all variants. | 2026-11-18 | F-005 |
| A-18 | Money formatters throw on non-integer amounts instead of truncating; QtyStepper never steps below min, at min the minus emits remove. | 2026-11-18 | F-005 |
| A-19 | API error body is always {code, message, fields}; fields is null when empty, else maps dotted pydantic paths (body.name) to the pydantic error type; message is English developer text, clients translate by code only. | 2026-11-18 | F-006 |
| A-20 | HTTPException 404 -> not_found, other statuses -> http.<status>; unhandled exceptions -> 500 internal, logged and never returned. Frontend maps non-shape bodies to internal (>=500) or http.<status>, failed fetch to network. | 2026-11-18 | F-006 |
| A-21 | Dotted error codes are nested catalogue keys (errors.validation.failed); fallbacks errors.unknown and errors.field.invalid. | 2026-11-18 | F-006 |
| A-22 | Locale is stored per surface in localStorage key yetkaz.locale.<surface>; customer and staff offer uz/ru (default uz), admin offers uz/ru/en (default en); the layout applies it on setup. Server-side user locale comes with accounts. | 2026-11-18 | F-006 |
| A-23 | HTTPException 401 -> unauthorized, 403 -> forbidden; any HTTPException with status >= 500 returns the generic internal body, never its detail. | 2026-11-18 | F-006 |
| A-24 | Login resolves the single store by slug 'main' (D-02); seed creates store 'Yetkaz'/main if missing. Usernames are trimmed and lower-cased; login is case-insensitive. | 2026-11-18 | F-007 |
| A-25 | Owner seed is idempotent (existing owner untouched); runs in lifespan when SEED_ON_STARTUP (default true) and via make seed; a missing or short OWNER_PASSWORD logs an error and the app still starts, make seed exits 1. | 2026-11-18 | F-007 |
| A-26 | Access token is JWT HS256 (sub/store/roles/typ/exp, 15 min) trusted by guards without a DB hit; refresh tokens are opaque, stored as sha256, rotated on refresh (30 d). Empty SECRET_KEY: random per-process key in dev/test, startup error elsewhere. | 2026-11-18 | F-007 |
| A-27 | Auth cookies: access_token path /api, refresh_token path /api/auth; httpOnly, SameSite=Lax, Secure unless APP_ENV is dev/test. | 2026-11-18 | F-007 |
| A-28 | Token TTLs and login/logout audit are deferred to the settings registry (F-009) and audit log features; they must register them there. | 2026-11-18 | F-007 |
| A-29 | /staff admits all six staff roles (owner and admin included); /admin admits owner and admin only. After login owner/admin land on /admin, others on /staff. The next param must start with a single '/', no backslash or control chars, never /login. | 2026-11-18 | F-007 |
| A-30 | Frontend API client refreshes once on auth.session_expired, concurrent requests share one refresh, a failed refresh signs out locally; sign-out clears the local session even if the server call fails. | 2026-11-18 | F-007 |
| A-31 | Replaying a revoked refresh token revokes all of that user's live refresh tokens; a lost rotation race is plain session_expired without family revocation. DomainError.keep_changes=True makes the unit of work commit before the error response. | 2026-11-18 | F-007 |
| A-32 | Login throttle: in-memory (one process), 5 failures per username or 20 per IP in 15 min -> 429 auth.too_many_attempts; success resets the username counter; blocked requests skip the hasher. X-Forwarded-For is not trusted yet: the deploy feature must configure trusted proxy IPs or the IP limit applies to everyone. | 2026-11-18 | F-007 |
| A-33 | Outside dev/test the app refuses to start with an empty SECRET_KEY, the .env.example placeholder, or a key under 32 bytes. argon2 hashing runs in asyncio.to_thread. | 2026-11-18 | F-007 |
| A-34 | Guards call /api/auth/me once per page load; a failed refresh calls onSessionLost once and the router sends staff/admin pages to /login?next=<current>; public pages stay put. Login and forbidden pages are standalone on the staff locale surface (uz/ru). | 2026-11-18 | F-007 |
| A-35 | F-009 must register these F-007 constants as settings: auth.access_ttl_minutes 15, auth.refresh_ttl_days 30, auth.login_max_failures_per_username 5, auth.login_max_failures_per_ip 20, auth.login_failure_window_minutes 15. The audit feature must record login, logout and failed login. | 2026-11-18 | F-007 |
| A-36 | Failed-login audit persists via InvalidCredentials.keep_changes = True; login writes nothing else on that path. TooManyAttempts is not audited; logout is recorded only when a live refresh token was revoked. | 2026-11-18 | F-008 |
| A-37 | Audit date filters are inclusive UTC calendar days; pagination is keyset on (created_at desc, id desc) with an opaque base64url cursor; created_at comes from the Clock port; audit_log is append-only with no updated_at. | 2026-11-18 | F-008 |
| A-38 | Audit snapshots are made JSON-safe in core (Decimal->str, datetime->ISO, enum->value, sets sorted) and drop password, password_hash, token_hash, access_token, refresh_token keys. | 2026-11-18 | F-008 |
| A-39 | Audit context (store, actor, ip) comes from a valid access cookie, else empty; services may pass store_id/actor_id explicitly. actor_id/impersonator_id FK users ON DELETE SET NULL. | 2026-11-18 | F-008 |
| A-40 | Admin navigation is a role-gated list in src/core/domain/adminNav.ts; every admin page adds its entry there. DataTable is a base component; the audit diff opens in a side sheet; arrays in snapshots are compared as one value. | 2026-11-18 | F-008 |
| A-41 | Supersedes A-37 on dates: audit date filters are inclusive Asia/Tashkent calendar days (D-42), converted to UTC; backend STORE_TIME_ZONE in app/core/timezone.py, frontend storeTimeZone in src/core/domain/audit.ts; F-009 registers store.time_zone. | 2026-11-18 | F-008 |
| A-42 | Audit snapshots strip keys case-insensitively that contain password, secret or token, or end in _key (key, keyboard kept). audit.record treats an explicit actor_id=None as no actor; omitting it uses the request context. | 2026-11-18 | F-008 |
| A-43 | Admin query params that are ids are typed UUID so bad input is validation.failed, not 500; cursors validate their ids (audit.invalid_cursor). | 2026-11-18 | F-008 |
| A-44 | Settings are store-scoped rows in config_values; resolution env (secret or env-only) -> DB override -> default; per-request cache in SettingsService dropped on write, no cross-process cache. Code reads settings only as settings.get("group.key", store_id) so the static registry test can scan for keys. | 2026-11-18 | F-009 |
| A-45 | Non-secret env values (TELEGRAM_BOT_USERNAME, CLICK_SERVICE_ID, CLICK_MERCHANT_ID, PAYME_MERCHANT_ID) are shown read-only (settings.env_only). Settings audit: settings.update/settings.reset, entity setting, entity_id key, before/after {key, value}; secrets never written or audited. | 2026-11-18 | F-009 |
| A-46 | store.time_zone is an enum with the single option Asia/Tashkent; STORE_TIME_ZONE constant stays in use until a second zone is allowed. store.name setting is separate from stores.name. | 2026-11-18 | F-009 |
| A-47 | Money labels in backend source use 'UZS' because ruff RUF001 rejects the ‘ in so‘m; user-facing currency text comes from frontend i18n. | 2026-11-18 | F-009 |
| A-48 | Settings page: decimal input accepts a comma and sends a string; int must be whole; json is parsed before Save is enabled; row errors show fields[key] via errors.field.* else errors.settings.<code>; read-only rows show only Set/Not set and the env var name. | 2026-11-18 | F-009 |
| A-49 | Setting and flag labels/descriptions are English and live in the backend registries (ARCH 8, D-10: en is the admin language); the admin page shows them as given even when the admin UI is switched to uz or ru. Group titles and controls are translated. | 2026-11-18 | F-009 |
| A-50 | Setting int values are bounded to ±(2**53-1) on both ends (JS safe integers); decimals are plain digit strings up to 40 chars; json values reject NaN/Infinity and are capped at 64 KB; order.min_total max is 100 000 000 so‘m. | 2026-11-18 | F-009 |
| A-51 | Flags live in app/core/flags (own module); store-scoped feature_flags rows; code reads flags only as flags.is_on("key", store_id) with a literal key. Public GET /api/flags resolves store slug main, ignores cookies, returns registry defaults if no store exists. frontend/src/core/flags/keys.ts must list exactly the backend flag keys (backend test reads it from /repo). | 2026-11-18 | F-010 |
| A-52 | Staff rules: owner may manage everyone; admin may manage non-owners and may not grant owner; nobody may deactivate themselves or drop their own owner/admin role; the last active owner can never lose owner or be deactivated (checked by a plain read, no row lock). | 2026-11-18 | F-011 |
| A-53 | Usernames are 3-32 chars [a-z0-9._-] after trim and lower-case (staff.invalid_username). StaffService loads the acting user from the DB, not from JWT claims. Password reset and deactivate revoke refresh tokens only; access tokens expire within 15 min. | 2026-11-18 | F-011 |
| A-54 | Staff audit: staff.create, staff.roles, staff.password_reset, staff.deactivate, staff.activate with {username, roles, active}; no-op changes write no audit row. | 2026-11-18 | F-011 |
| A-55 | Admin pages use AdminPageHeader (title + primary action slot). Admin forms open as an inline panel above the table, not a dialog. When an admin edits roles, roles hidden from them are sent back unchanged. | 2026-11-18 | F-011 |
| A-56 | Admins may reset passwords of and deactivate other admins (lateral, not escalation); only owners can act on owners. The last-owner check locks active owner rows FOR UPDATE. Impersonation must block /api/admin/staff/{id}/password and must load the real actor, not the impersonated user, in StaffService. | 2026-11-18 | F-011 |
| A-57 | Clarifies A-56: while impersonating, every service acts as the target (target roles and actor_id) with impersonator_id on every audit row; this never exceeds the actor's rights because admins cannot impersonate owners. Password endpoints refuse outright (impersonation.blocked). | 2026-11-18 | F-012 |
| A-58 | Impersonation uses a separate httpOnly cookie 'impersonation' (JWT typ imp, TTL setting auth.impersonation_ttl_minutes default 60) honoured only with a valid actor access token for an active owner/admin of the same store; the actor's own cookies are untouched; logout clears it. | 2026-11-18 | F-012 |
| A-59 | Each impersonated request writes an impersonation.request audit row from an ASGI middleware after the response in its own unit of work, so it persists when the handler fails; write failures are logged only. Every /password or /payments route must use NotImpersonating (route-table scan test). | 2026-11-18 | F-012 |
| A-60 | ImpersonationBanner sits first inside each layout's fixed header; View as is hidden for self, inactive users, owner rows for non-owners, and while already impersonating; Stop treats impersonation.not_active as success. | 2026-11-18 | F-012 |
| A-61 | Reverses A-56's 'load the real actor in StaffService': services act as the impersonated target (see A-57). Do not change StaffService back; safety comes from admins never impersonating owners and DB rechecks on every request. | 2026-11-18 | F-012 |
| A-62 | Login deletes the impersonation cookie, refresh keeps it, stop always deletes it. A request whose impersonation cookie no longer resolves gets 409 impersonation.ended (handler not run, cookie deleted, except auth/stop/health/flags routes); the client reloads /me once and shows a notice. | 2026-11-18 | F-012 |
| A-63 | Dev page API: GET /api/admin/dev/available, /summary and /health (owner/admin; summary/health 404 dev.unavailable unless APP_ENV=dev or flag admin.dev_page). Reads fixed paths under REPO_DIR, refuses .env*, tolerates bad files via a problems list. Verify staleness is not computed (no git in the container): age only. Run outcome: lost event -> lost, secs >= subagent_hard_seconds -> cut_off, open start -> running. | 2026-11-18 | F-013 |
| A-64 | Dev page agent runs have no feature column (agents.jsonl rows carry no feature id). Oversized .jsonl kit files are read from the tail; other oversized files report 'too large'. Open runs older than hard limit + lost grace show as lost. Dev availability reloads when the signed-in user changes. | 2026-11-18 | F-013 |
| A-65 | Worker wiring lives in app/infra/worker.py and app/worker_main.py (not app/worker/) because the import contract forbids app.worker reaching sqlalchemy. Compose service 'worker' runs docker/worker-entry.sh on the py image. | 2026-11-18 | F-014 |
| A-66 | Jobs: one job claimed per loop with FOR UPDATE SKIP LOCKED; attempt counted at claim; give up at system.job_max_attempts (5); backoff min(cap 3600, 10*2^(n-1)) s; running jobs locked longer than system.job_lock_timeout_seconds (600) are reclaimed; last_error is 'Class: message' truncated to 2000 chars; unknown kinds are refused at enqueue (jobs.unknown_kind). | 2026-11-18 | F-014 |
| A-67 | worker_heartbeats is a process table without store_id; health worker_status ok if last heartbeat within max(3 x poll, 10 s), else stale, absent if none; queue depth = queued + running. | 2026-11-18 | F-014 |
| A-68 | Jobs are at-least-once; handlers must be idempotent. The worker refreshes locked_at of its running job each poll; a stale job at or past system.job_max_attempts (main store) is failed with 'lock expired'. last_error masks registered secret env values. Worker ids are hostname:pid:random; old heartbeat rows are pruned on the first heartbeat. | 2026-11-18 | F-014 |
| A-69 | E2E: e2e/ project with @playwright/test 1.65.1 on image mcr.microsoft.com/playwright:v1.65.1-noble (compose profile e2e, env_file .env for owner credentials). Base URL http://web:9042, testIdAttribute data-test. scripts/verify.d/e2e.sh runs it inside make verify and skips only when web or py is not running. Smoke tests must restore any data they change. | 2026-11-18 | F-015 |
| A-70 | The e2e container gets only OWNER_USERNAME/OWNER_PASSWORD (compose interpolation), not the whole .env; Playwright traces are off (screenshots on failure) so typed passwords never land in test-results. The smoke snapshots the setting first and restores it exactly (PUT the old override or DELETE when there was none). | 2026-11-18 | F-015 |
| A-71 | F-016 creates the categories and products tables (schema only, exactly per ARCH 4: products name_uz, name_ru, unit piece/kg/l/pack, step, is_weighed, price BIGINT so‘m, last_cost, shelf_location, track_expiry, low_stock_threshold, active, search_text) so make seed can load demo catalog data. F-101/F-102 add services, APIs and pages on these tables and must extend, not recreate, them. | 2026-11-18 | F-016 |
| A-72 | Demo staff demo.<role> (admin, operator, picker, courier, cashier) are created by make seed through StaffService with the owner as actor; password DEMO_STAFF_PASSWORD if 12+ chars, else a random never-logged password per user (owner resets it in /admin/staff); existing users are left alone. | 2026-11-18 | F-016 |
| A-73 | Demo catalog lives in backend/app/seed_catalog.json and is insert-only by natural key (category: store+parent+name_uz, product: store+name_uz); no audit rows; seeded only by make seed, app startup seeds only the owner. | 2026-11-18 | F-016 |
| A-74 | normalise_search_text (core/catalog/search.py) lower-cases, maps ' ` ´ ‘ ’ ʼ to ʻ, joins uz and ru names and collapses spaces; products.search_text has a GIN trigram index; products CHECK unit in (piece,kg,l,pack), step > 0, price >= 0. | 2026-11-18 | F-016 |
| A-75 | Categories: tree at most 3 levels deep (moved subtree counted); admin reorder via up/down buttons sending the full sibling id list, no drag and drop; both uz and ru names required (trimmed 1..200, category.name_invalid); sibling name_uz unique case-insensitively in the service. | 2026-11-18 | F-101 |
| A-76 | A category with products or child categories cannot be deleted (category.has_products / has_children). The DB backs it: products.category_id FK is ON DELETE RESTRICT (migration f101), and constraint violations in SqlCategoryRepo map to the same domain errors, as does the sibling-name unique constraint (category.name_taken). | 2026-11-18 | F-101 |
| A-77 | Admin category list reloads from the server after every change; rows show name_uz with name_ru beneath regardless of UI language. New frontend API modules sit in src/core/api/<area>.ts on top of the exported client.request. | 2026-11-18 | F-101 |
| A-78 | F-102 creates product_aliases (text, source manual/learned, hits; unique store+product+lower(text)); admins edit manual aliases on the product form, learned aliases are read-only there; learned aliases and the alias review page belong to F-307. search_text = normalise_search_text(names + all aliases), rebuilt on every product write. | 2026-11-18 | F-102 |
| A-79 | Products: is_weighed only for kg and l; price is a strict integer so‘m; last_cost is not editable on the product form (receiving sets it). Price changes write a separate product.price audit row besides product.update (changed fields only; no-op writes nothing). | 2026-11-18 | F-102 |
| A-80 | Admin product list: offset paging (limit <= 100) with total; status filter defaults to all; category filter includes descendants, unknown category returns empty; search is per-word ILIKE on normalised search_text (trigram GIN), ranking left to F-205. | 2026-11-18 | F-102 |
| A-81 | Admin product form PATCH sends only changed keys; product.* errors carry no fields, the frontend maps codes to fields; after create the form replaces the route with /admin/products/:id. | 2026-11-18 | F-102 |
| A-82 | Corrects A-81: product.* errors do carry fields when the service knows the field; the frontend still maps codes to fields as a fallback. Product name_uz uniqueness is case-insensitive in the service (like A-75), the DB constraint stays exact-match. PATCH aliases null clears manual aliases like []. | 2026-11-18 | F-102 |
