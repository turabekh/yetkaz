# Yetkaz — product requirements

## 1. Summary

A store system for one medium-sized shop in Andijon. Inventory is the core. Customers order through Telegram (voice, text or a Mini App catalog) or a standalone web app; staff pick and pack; the store's couriers or Yandex deliver. A POS is added later and uses the same stock ledger.

The reference experience is Walmart pickup-and-delivery: the customer orders from home, staff walk the shelves, substitutions are agreed in a tap, and the order arrives packed.

## 2. People

| Role | Device | What they do |
|---|---|---|
| Customer | Phone, Telegram or browser | Orders by voice, text or catalog; tracks the order; approves substitutions |
| Operator | Desktop or tablet | Resolves unclear voice orders, approves transfers, assigns deliveries, phones customers |
| Picker | Phone | Walks the pick list, enters weights, proposes substitutions, packs |
| Courier | Phone, Telegram | Receives jobs in the bot, navigates, marks delivered, records cash |
| Cashier | Phone or tablet | Rings up walk-in sales in Quick sell |
| Owner / admin | Desktop | Catalog, prices, receiving, stocktake, reports, settings, flags, staff |
| Developer | Desktop | Watches the build and the system on the admin dev page |

Customers are often not confident with apps but use Telegram daily. Many will prefer sending a voice note to browsing a catalog.

## 3. Principles

1. **Voice first, catalog second.** The fastest path is: hold the microphone, say the list, tap confirm.
2. **Nothing is ordered without a confirm tap.** The system proposes; the customer agrees.
3. **A person covers what the machine cannot.** Low-confidence voice orders go to the operator, and the fix teaches the system.
4. **Stock is a ledger.** Every change is a movement with a reason and an author.
5. **One thumb, large targets, few words.** Customer and picker screens work one-handed, in sunlight, on a small Android phone, on a slow connection.
6. **Everything adjustable is a setting.** Fees, limits, texts, providers and flags live in the admin, with an audit trail.

## 4. Scope by phase

| Phase | Name | Outcome |
|---|---|---|
| 0 | Foundation | Running stack, staff sign-in, settings, flags, audit log, impersonation, dev page |
| 1 | Catalog and inventory | The owner can manage products, receive stock, count stock, write off, and sell in store with Quick sell |
| 2 | Ordering and fulfilment | A customer can order from the catalog, staff pick and pack, an own courier delivers, cash or transfer |
| 3 | Voice | A customer can order by voice note or typed list; the operator console handles the unclear ones |
| 4 | Integrations and POS | Yandex Delivery, Click, Payme, a full POS, reports, Android app |

Phases 0–2 are a usable store. The backlog with acceptance lines is `docs/features.json`.

## 5. Main flows

### 5.1 Voice order in Telegram

1. Customer sends a voice note to the bot: "ikki kilo kartoshka, bir litr yog‘, to‘rtta non".
2. Bot answers within a few seconds with "listening" feedback, then a proposed cart: each line with name, quantity, price, and the total.
3. Where the request is ambiguous ("yog‘"), the bot shows up to three choices as buttons, preferring what this customer bought before.
4. Customer taps Confirm, or Edit (opens the Mini App cart), or sends another voice note to add or change.
5. Bot asks for the address the first time (share location, landmark, phone), then remembers it.
6. Order is placed. Status updates arrive in the same chat.

If confidence is below the threshold, the customer is told "an operator is checking your order" and the operator builds the cart; the customer still confirms it.

### 5.2 Catalog order (Mini App or PWA)

Home shows a large microphone button, search, "buy again", and categories. Product cards show photo, name, price per unit and availability. Quantity steppers respect the unit (pieces step by 1, kg by 0.5). Cart, address, delivery fee, payment method, substitution preference, confirm.

### 5.3 Picking and packing

1. A confirmed order appears in the picker queue, oldest first, with a promised time.
2. The pick list is sorted by shelf location. The picker taps or scans each item.
3. Weighed items ask for the actual weight; the line price updates.
4. Missing item: the picker chooses a substitute or marks it out. The customer's substitution preference decides what happens next.
5. When every line is resolved the picker marks the order packed, with the number of bags.

### 5.4 Delivery

The operator (or an auto-rule) assigns the packed order to an own courier or to Yandex. An own courier gets a bot message with the pin, landmark, phone, total to collect, and buttons: Picked up, Delivered, Problem. With Yandex in manual mode the operator pastes the tracking link; in API mode the system creates the claim and follows its status.

### 5.5 Receiving stock

Choose supplier, scan or search products, enter quantities and cost, optional expiry date, post. Posting creates receipt movements and updates the last cost.

### 5.6 Stocktake

Start a count for a category or the whole store, scan and count, review differences, post. Posting creates adjustment movements.

### 5.7 Quick sell

Scan or search, adjust quantities, see the total, choose cash or card, done. Creates in-store sale movements. Works on a phone camera or a USB scanner.

## 6. Modules

- **Catalog:** categories, products, units, barcodes, photos, shelf locations, prices, aliases, import from CSV.
- **Inventory:** suppliers, receipts, movements, levels, reservations, write-offs, stocktakes, low-stock and expiry alerts, valuation.
- **Orders:** carts, checkout, order state machine, payments, substitutions, cancellations, reorder.
- **Fulfilment:** picker queue, pick list, packing, handoff.
- **Delivery:** zones and fees, own couriers, Yandex (manual, then API), dispatch rules, tracking.
- **Voice:** intake, transcription, matching, cart proposal, operator console, alias learning, evaluation.
- **Telegram:** bot for customers, couriers and staff; Mini App shell; notifications.
- **Admin:** staff and roles, settings, feature flags, audit log, impersonation, dev page, reports.

## 7. Qualities

- **Languages:** Uzbek (Latin) and Russian for customers and staff; English for admin and dev pages.
- **Speed:** customer home usable in under 3 seconds on a mid-range Android phone on 3G; bot replies to a voice note with a first acknowledgement in under 2 seconds.
- **Resilience:** the picker screen keeps working through short connection drops and syncs when back.
- **Safety:** role checks on every endpoint; audit log for stock, price, settings, flags, impersonation and order overrides.
- **Privacy:** voice notes are kept 30 days by default (`voice.retention_days`), then deleted.
- **Accessibility:** touch targets at least 48 px, text contrast at least 4.5:1, status never by colour alone.

## 8. Not in v1

Multi-store switching, loyalty and promotions, supplier ordering, courier route optimisation, fiscal register integration, accounting export, iOS app.

## 9. Things only the store can supply

None of these block the build; each has a fake or a default.

- Store name, logo, phone, opening hours, address pin.
- Telegram bot token (from BotFather).
- Speech-to-text and LLM keys, and 50–100 real voice notes for the evaluation set.
- Delivery zones and fees; minimum order.
- Yandex Delivery business account and, later, an API token.
- The product list with barcodes and prices (CSV import is provided).
- Click and Payme merchant details (phase 4).
