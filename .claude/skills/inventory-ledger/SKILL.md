---
name: inventory-ledger
description: Rules for stock in Yetkaz - movements, levels, reservations, receipts, stocktakes, weighed items, availability. Load before touching anything that reads or changes stock, including orders, picking, quick sell and POS.
---

# Inventory ledger

## The one rule

Stock changes only through `InventoryService.post(movements)`. Nothing else writes `stock_movements` or `stock_levels`.

## Movement

`product_id, qty (signed), type, ref_type, ref_id, unit_cost?, expiry_date?, user_id, note?`

| Type | Sign | Created by |
|---|---|---|
| `receipt` | + | posting a supplier receipt, CSV opening stock |
| `sale_online` | − | picker marks a line picked |
| `sale_instore` | − | Quick sell, later POS |
| `writeoff` | − | damaged, expired, lost |
| `return` | + | cancelled after picking, customer return |
| `adjust` | ± | stocktake posting, manual correction |

Movements are never updated or deleted. A mistake is corrected by a counter-movement that references the original document.

## Levels and reservations

- `stock_levels(product_id, on_hand, reserved)`; `available = on_hand − reserved`.
- `post` runs in one transaction: lock the level rows `FOR UPDATE` in product-id order, insert movements, update `on_hand`.
- `reserve(order)` raises `reserved` when an order is confirmed. `release(order_item)` lowers it when the line is picked, substituted, marked out, or the order is cancelled.
- Picking a line = `sale_online` for `picked_qty` plus release of `requested_qty`, in the same transaction.
- Negative `on_hand` is allowed when `inventory.allow_negative` is true and is listed on the stock page under "negative".

## Availability for customers

`out` if available ≤ 0; `low` if available ≤ product threshold (or `inventory.low_default`); otherwise `in`. Customers never see numbers.

## Weighed items

Requested 2.000 kg, picked 2.150 kg: the line total is recalculated from the picked weight; the sale movement is −2.150; the reservation released is 2.000. Over `picking.overweight_pct` needs customer approval first.

## Stocktake

- Starting a count freezes `expected` per product at that moment.
- Posting computes `counted − (expected + net movements since start)` and posts `adjust` for the difference, so sales made during the count are not double-counted.

## Cost and value

`receipt` sets `products.last_cost`. Stock value = `on_hand × last_cost`. Sales movements store the cost at the time for later margin reports.

## Tests that must exist

- Sum of movements equals `on_hand` after any sequence of posts (property test).
- Two concurrent posts on the same product both apply.
- Cancel paths release exactly what was reserved, at every order status.
- Stocktake posting with movements during the count.
