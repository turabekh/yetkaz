# Architecture

## 1. Shape

```
Telegram ──► bot (aiogram) ─┐
Mini App / PWA / staff /    ├─► FastAPI ─► core services ─► PostgreSQL
admin (one Quasar build) ───┘                 │
                                   ports: stt, llm, telegram, delivery,
                                   payments, storage, clock
worker (jobs table) ──────────────────────────┘
```

One backend image runs three processes: `api`, `bot`, `worker`. One frontend build serves customer, staff and admin routes.

## 2. Repository layout

```
backend/
  app/
    core/        domain: entities, services, ports, errors. Pure Python.
      catalog/ inventory/ orders/ fulfilment/ delivery/ voice/ accounts/ settings/ audit/
    infra/       adapters: db (models, repos), telegram, stt, llm, yandex, payments, storage
    api/         FastAPI routers, schemas, deps, auth
    bot/         aiogram routers, keyboards, texts
    worker/      job runner and job handlers
    main.py  bot_main.py  worker_main.py
  migrations/    Alembic
  tests/         unit/ (core, no db)  integration/ (db, api)  factories.py
frontend/
  src/
    core/        api client, stores, domain helpers, i18n, telegram bridge. No Quasar imports.
    ui/          layouts, pages, components (Quasar)
      customer/ staff/ admin/
    router/
  tests/
```

## 3. Layering rules (enforced)

- Backend, `import-linter`: `app.core` imports none of `app.infra`, `app.api`, `app.bot`, `app.worker`. `app.api` and `app.bot` do not import each other. Only `app.infra.db` imports SQLAlchemy models.
- Frontend, ESLint `no-restricted-imports`: files under `src/core` cannot import `quasar` or `src/ui`. Pages hold no business logic; they call stores.
- Core services receive ports through constructors. Tests pass fakes.

## 4. Data model

All tenant tables carry `store_id`, `created_at`, `updated_at`. Money is `BIGINT` so‘m. Quantities are `NUMERIC(12,3)`.

**Accounts:** `stores`, `users` (phone, username, password_hash, telegram_id, locale, roles[]), `addresses` (user, lat, lng, landmark, street, phone, is_default).

**Catalog:** `categories` (tree, sort), `products` (name_uz, name_ru, unit: piece|kg|l|pack, step, is_weighed, price, last_cost, shelf_location, track_expiry, low_stock_threshold, active, search_text), `product_barcodes`, `product_photos`, `product_aliases` (text, source: manual|learned, hits).

**Inventory:** `suppliers`, `receipts` + `receipt_lines` (qty, cost, expiry_date), `stock_movements` (product, qty signed, type, ref_type, ref_id, unit_cost, expiry_date, user, note), `stock_levels` (product, on_hand, reserved), `stocktakes` + `stocktake_lines`, `sales` + `sale_lines` (Quick sell, later POS).

Movement types: `receipt`, `sale_online`, `sale_instore`, `writeoff`, `return`, `adjust`.

**Orders:** `carts` + `cart_items`, `orders` (number, customer, address snapshot, status, substitution_policy, source: catalog|voice|text|operator, totals, payment_method, note), `order_items` (requested_qty, picked_qty, unit_price, line_total, status: pending|picked|substituted|out, substitute_for), `order_events` (status changes with actor), `payments` (method: cash|transfer|click|payme, amount, status), `substitution_requests`.

**Delivery:** `delivery_zones` (centre, radius_km, fee, free_from), `deliveries` (order, provider: own|yandex, courier, status, fee, external_id, tracking_url, cash_collected).

**Voice:** `voice_requests` (user, telegram_file_id, audio_path, duration, provider, transcript, parsed jsonb, confidence, status: received|transcribed|proposed|needs_operator|confirmed|discarded, operator, cart).

**Platform:** `config_values` (key, value jsonb, updated_by), `feature_flags` (key, enabled, updated_by), `audit_log` (actor, impersonator, action, entity, entity_id, before, after, ip), `jobs` (kind, payload, run_at, attempts, status, last_error), `notifications`.

## 5. Stock rules

- The only way to change stock is `InventoryService.post(movements)`. It inserts movements and updates `stock_levels` in one transaction, locking the level rows in product-id order.
- `available = on_hand - reserved`. Customer availability: `out` if available ≤ 0, `low` if available ≤ threshold, else `in`.
- Order confirmed → reserve requested quantities. Item picked → `sale_online` movement for the picked quantity and release of the reservation. Order cancelled → release reservations; if already picked, `return` movements.
- Negative on-hand is allowed and flagged (`inventory.allow_negative`, default true) because the shelf is the truth, not the database.
- Valuation uses last cost in v1.

## 6. Order state machine

```
draft ─► confirmed ─► picking ─► packed ─► out_for_delivery ─► delivered
            │            │          │             │
            │            ▼          │             ▼
            │     awaiting_customer │       delivery_failed ─► out_for_delivery | cancelled
            ▼            │          ▼
        cancelled ◄──────┴──────────┘
```

Transitions live in `core/orders/machine.py` as a table: (from, event, role) → to. Illegal transitions raise `IllegalTransition`. Every transition writes an `order_events` row and queues a customer notification.

## 7. Ports and adapters

| Port | Adapters | Selected by |
|---|---|---|
| `SpeechToText` | `fake`, `elevenlabs`, `aisha` | `voice.stt_provider` |
| `OrderParser` (LLM) | `fake`, `anthropic` | `voice.llm_provider` |
| `Messenger` | `fake`, `telegram` | env `TELEGRAM_BOT_TOKEN` present |
| `DeliveryProvider` | `own`, `yandex_manual`, `yandex_api`, `fake` | per delivery |
| `PaymentProvider` | `cash`, `transfer`, `click`, `payme`, `fake` | per payment, flags |
| `FileStorage` | `local`, `memory` | env |
| `Clock` | `system`, `fixed` | tests |

Adapters for services whose API details are not in this repo (ElevenLabs, Aisha, Yandex, Click, Payme) are written from the provider's current documentation at build time. If the documentation cannot be reached, build the adapter against the port with a recorded-shape fake, mark the feature's live check in `docs/LIVE_CHECKS.md`, and do not invent endpoint details.

## 8. Settings, flags, audit

- **Settings registry** (`core/settings/registry.py`): every setting is declared once with key, type, default, group, label, description, bounds, `secret`. Resolution: database override → default. Secrets resolve from environment only and the API returns `is_set` instead of the value.
- **Flags registry**: key, default, description. `flags.is_on("pay.click")` in core; `v-if="flags.on('pay.click')"` in UI.
- A CI test fails if code reads a setting or flag that is not registered, or if a registered one has no label in `en`.
- **Audit**: `audit.record(action, entity, before, after)` is called by services, not routers. Settings, flags, prices, stock posts, order overrides, role changes and impersonation are always recorded.

## 9. Auth

- Staff: username + password (argon2id), access token (15 min) and refresh token (30 days) in httpOnly cookies.
- Customer: Telegram Mini App `initData` verified with the bot token; Telegram login on the PWA; or phone + password. All produce the same session.
- Impersonation: `POST /api/admin/impersonate/{user_id}` issues a session with `imp` claim. Middleware blocks payment and password endpoints when `imp` is set.

## 10. Telegram

- `bot/` handlers are thin: parse the update, call a core service, render the result with `bot/texts` and `bot/keyboards`.
- Tests drive handlers with constructed updates and a fake `Messenger`; no network.
- Mini App: the frontend detects `window.Telegram.WebApp`, sends `initData` to `/api/auth/telegram-webapp`, applies safe-area and back-button behaviour through `src/core/telegram.ts`.

## 11. Dev page

In development the repo is mounted read-only at `/repo` in the backend container. `GET /api/admin/dev/*` reads:

- `/repo/docs/features.json` → progress by phase, current feature, blocked list
- `/repo/.claude/state/agents.jsonl` → subagent runs with durations and outcomes
- `/repo/.claude/state/verify.json` and `history.jsonl` → last verify, finished features
- `/repo/docs/INBOX.md`, `/repo/docs/HANDOFF.md`, `/repo/docs/kit/LEARNINGS.md`
- `/repo/.claude/agents`, `/repo/.claude/skills`, `/repo/.claude/kit-config.json` → kit configuration, read-only

It also shows system health: database, worker heartbeat, job queue depth, port adapters in use, which secrets are set. The page exists only when `APP_ENV=dev` or flag `admin.dev_page` is on.

## 12. Tests

- `tests/unit`: core services with fakes; fast; no database.
- `tests/integration`: repositories and API against a real Postgres schema created per test session, each test in a rolled-back transaction.
- Frontend: Vitest for `src/core`, component tests for the few complex components (stepper, pick line, cart proposal).
- End-to-end smoke (Playwright, in a container) is added in F-014 and covers one happy path per phase.

## 13. Ports and environment

Postgres 5442, backend 8042, frontend 9042. Everything runs through `docker compose`; see `Makefile`.
