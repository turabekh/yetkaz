---
name: admin-console
description: How the Yetkaz admin area works - settings registry, feature flags, audit log, impersonation, the dev page and what every new feature must register there. Load when building or extending anything under /admin, or when a feature adds a setting, flag or audited action.
---

# Admin console

The admin area is how the owner runs the store and how the developer watches the build. It exists from phase 0, and every later feature plugs into it.

## Every feature must

1. Register its tunables as settings (never hard-code a fee, limit, threshold, timeout, template or provider).
2. Put anything risky or not yet live behind a flag.
3. Record audited actions from the service.
4. Add its pages to the admin navigation with the right roles.
5. Add its adapter and job health to the dev page's system health list when it introduces a port or a job.

## Settings

Registry entry: `key` (`group.name`), `type` (int, decimal, bool, str, enum, text, json), `default`, `group`, `label`, `description`, optional `min`/`max`/`options`, `secret`.

- Groups in the UI: Store, Orders, Delivery, Picking, Inventory, Voice, Telegram, Payments, Auth, System.
- Page: search box, groups as sections, each row shows label, description, current value, default, who changed it and when. Edit inline with a typed control; "Reset" returns to default. Save is per row.
- Secrets: never editable or readable; show "set" or "not set" and the name of the environment variable.
- API: `GET /api/admin/settings`, `PUT /api/admin/settings/{key}`, `DELETE /api/admin/settings/{key}` (reset). Validation errors use `{code, fields}`.

## Flags

Registry entry: `key`, `default`, `label`, `description`. Page: list with toggle, description, last change. Frontend loads flags at start into a store; `flags.on("pay.click")`.

Initial flags: `admin.dev_page`, `auth.sms_otp`, `pay.click`, `pay.payme`, `delivery.yandex_api`, `voice.auto_propose`, `voice.app_mic`, `pos.enabled`.

## Audit log

Columns: time, actor, impersonator, action, entity, summary. Row opens a before/after diff. Filters: actor, action, entity type, date range. Read-only for everyone.

## Impersonation

"View as" on any user row. While active: a fixed banner with the user's name and a Stop button on every page; payment and password endpoints refuse; each request is audited with both ids. Owner cannot be impersonated by an admin.

## Dev page (`/admin/dev`)

Tabs:

- **Progress:** per-phase bars from `features.json`, the feature in progress with its acceptance checklist from HANDOFF, blocked features with their questions, finished features with commit and duration.
- **Agents:** recent subagent runs (type, duration, tool calls, outcome: stopped, cut off, lost), totals per agent type.
- **Health:** last verify result and age, database, worker heartbeat, queue depth, each port and its active adapter, each secret set or not.
- **Kit:** agents, skills and `kit-config.json`, read-only; learnings; kit changelog.
- **Components:** gallery of base components (F-005).

Data comes from `GET /api/admin/dev/*`, which reads files under `REPO_DIR`. Poll every 10 seconds. The whole page is absent unless `APP_ENV=dev` or flag `admin.dev_page` is on. It never writes to the repo.

## Layout

Follow `docs/design/artboards/DevProgress.dc.html` and `Settings.dc.html`. Admin pages are in English by default and must still work at phone width: the side menu stacks above the content, toolbars wrap, wide tables scroll inside their own box.
