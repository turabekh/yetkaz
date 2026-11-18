---
name: frontend
description: Conventions for the Yetkaz Quasar app - core/ui split, stores, API client, i18n, tokens, Telegram Mini App behaviour, mobile-first rules. Load before writing or reviewing anything under frontend/src.
---

# Frontend conventions

## Structure

```
src/core/api/        typed client, one file per backend module, error mapping by code
src/core/stores/     Pinia stores: state + actions that call the api
src/core/domain/     pure helpers: money, quantity steps, availability, order status
src/core/i18n/       uz.ts ru.ts en.ts
src/core/telegram.ts Mini App bridge (no-op outside Telegram)
src/ui/base/         AppButton AppCard QtyStepper StatusPill MoneyText EmptyState MicButton
src/ui/customer/     layouts, pages, components
src/ui/staff/        picker, courier, quick sell
src/ui/admin/        inventory, orders, operator console, settings, flags, dev
```

`src/core` must not import `quasar`, `vue-router` instances from ui, or anything under `src/ui`. ESLint enforces it.

## Rules

- Script setup + TypeScript strict. No `any`; model API types in `src/core/api/types.ts`.
- Pages are thin: read from a store, render, emit intent to the store.
- Money is rendered only by `MoneyText` / `formatMoney` (space as thousands separator, "so‘m" suffix). Quantities by `formatQty(qty, unit)`.
- Every list has loading, empty and error states. Every mutation disables its button while pending and shows a result.
- Strings: add the key to uz, ru and en in the same change. Customer text is short, plain and polite.
- Colours, spacing, radii and type sizes come from the tokens (`docs/design/tokens.css` → Quasar variables and CSS custom properties). No hex values in components.
- Icons: one outlined icon set bundled with the app. No emoji as icons.

## Mobile first

- Design for 360 px wide first. Primary action sits in a bottom bar within thumb reach.
- Touch targets at least 48 px high; steppers and pick-list rows at least 56 px.
- Inputs use the right keyboard (`inputmode="decimal"` for weight, `tel` for phone).
- Picker and Quick sell keep working through a dropped connection: queue mutations in the store and replay in order; show a small "offline, will sync" banner.

## Telegram Mini App

- At start, `telegram.init()` reads `initData`; if present the app signs in with it and hides its own header in favour of Telegram's.
- Use the bridge for back button, main button, haptics and closing. Never touch `window.Telegram` outside `src/core/telegram.ts`.
- Respect the safe-area insets from the bridge. Keep the brand palette in both Telegram themes; switch to dark tokens when the theme is dark.

## Route groups

`/` customer (no sign-in needed to browse), `/staff/*` (roles picker, courier, cashier), `/admin/*` (owner, admin, operator). Guards read roles from the session store. Each group is a separate lazy chunk.

## Commands

```
docker compose exec -T web npm run lint
docker compose exec -T web npm run typecheck
docker compose exec -T web npm run test
docker compose exec -T web npm install <package>
```
