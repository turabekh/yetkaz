---
name: backend
description: Conventions for Yetkaz backend code - layers, services, repositories, migrations, API shape, settings and audit. Load before writing or reviewing anything under backend/app.
---

# Backend conventions

## Layers

```
api/ or bot/  →  core/<module>/service.py  →  core/<module>/ports.py
                                                   ▲
                                 infra/db/repos, infra/<adapter>
```

- `core` holds dataclass entities, services, port protocols and domain errors. It imports only the standard library, Pydantic and other `core` modules.
- `infra/db/models.py` holds SQLAlchemy models; repos map models to core entities. Models never leave `infra`.
- Routers do three things: validate input (schema), call one service method, shape output. No queries, no rules.
- Wiring lives in `api/deps.py` and `bot/deps.py`: build repos and adapters, pass them to services.

## A module's files

`entities.py`, `ports.py`, `service.py`, `errors.py` in core; `repo.py` in `infra/db/`; `router.py` and `schemas.py` in `api/<module>/`.

## Rules

- Async everywhere on the request path. One unit of work per request, committed in the dependency.
- Money: `int` so‘m, column `BIGINT`. Quantity: `Decimal`, column `NUMERIC(12,3)`. Never `float`.
- Every tenant query filters by `store_id`, taken from the session, never from the request body.
- IDs are UUIDv7 strings generated in core; order numbers are a per-store sequence.
- Domain errors carry a stable `code` (`stock.insufficient`, `order.illegal_transition`). One exception handler maps them to `{code, message, fields}` and an HTTP status.
- Pagination: `?limit=&cursor=`; responses `{items, next_cursor}`.
- Timestamps are timezone-aware UTC from the `Clock` port.

## Settings, flags, audit

- New tunable → `core/settings/registry.py` entry with type, default, group, bounds, English label and description. Read with `settings.get("group.key")`.
- New gated capability → `core/settings/flags.py` entry. Check with `flags.is_on("x.y")`.
- Anything an owner would want traced → `audit.record(action, entity, entity_id, before, after)` inside the service, in the same transaction.

## Migrations

- One Alembic revision per feature, named `<feature-id>_<what>`. Autogenerate, then read and fix it.
- Never edit a revision that an earlier feature committed; add a new one.
- Indexes for every foreign key and every column used in a filter or sort.

## Jobs

`jobs.enqueue(kind, payload, run_at=None)` inside the same transaction as the change that needs it. Handlers are idempotent: running twice must be safe.

## Commands

```
docker compose exec -T py uv run pytest -q tests/unit/<module>
docker compose exec -T py uv run ruff check . && docker compose exec -T py uv run ruff format .
docker compose exec -T py uv run lint-imports
docker compose exec -T py uv run alembic revision --autogenerate -m "F-xxx what"
docker compose exec -T py uv add <package>
```
