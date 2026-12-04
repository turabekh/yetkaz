# Yandex Delivery (Express / cargo claims) API — reference for F-402

Read from yandex.ru/support/delivery-profile/en/api/express/ on 2026-12-04. "(summary)" means only a summarised page was available; "unverified" means not found in the docs.

## Common

- Host `https://b2b.taxi.yandex.net` (setting `delivery.yandex_api_url`). All operations are `POST` under `/b2b/cargo/integration/v2/`.
- Headers: `Authorization: Bearer <token>` (secret `delivery.yandex_token`, env `YANDEX_DELIVERY_TOKEN`), `Accept-Language` (required; we send `ru`), JSON body.
- Errors: body `{"code": "...", "message": "..."}`. 400 bad request, 404 `not_found`, 409 conflict codes, 429 `too_many_requests`, 5xx.

## Operations

| Op | Path | Query | Body | 200 |
|---|---|---|---|---|
| estimate | `check-price` | – | `route_points[] {id, coordinates [lon, lat], fullname}`, `items[] {quantity, pickup_point, dropoff_point, weight?, size?}`, `requirements {taxi_class}` | `price` (Money string e.g. "12.50"), `currency_rules.code`, `distance_meters`, `eta` (minutes) |
| create | `claims/create` | `request_id` (1–128, idempotency; same value on retry) | `items[] {title, quantity, cost_value (string), cost_currency, pickup_point, droppof_point}` (sic), `route_points[] {point_id, visit_order, type source/destination, contact {name, phone, email for source}, address {fullname, coordinates [lon, lat], comment?}}`, `client_requirements {taxi_class}`, `emergency_contact {name, phone}`, `skip_client_notify`, `comment` | `id`, `status`, `version` (summary) |
| info | `claims/info` | `claim_id` | – | `id`, `status`, `version`, `updated_ts`, `pricing {offer {price}, final_price, currency}`, `performer_info {courier_name, car_model, car_number}`, `route_points[]`, `error_messages[]` |
| accept | `claims/accept` | `claim_id` | `{version}` | `id`, `status`, `version`. 409 `old_version`, `offer_expired`, `inappropriate_status` |
| cancel-info | `claims/cancel-info` | `claim_id` | – | `cancel_state` free / paid / unavailable, `price` |
| cancel | `claims/cancel` | `claim_id` | `{version, cancel_state}` | `id`, `status`, `version`. 409 `free_cancel_is_unavailable`, `state_mismatch` |

- Created claims go `new → estimating → ready_for_approval`; they must be accepted within 10 minutes of `ready_for_approval`, otherwise `failed`.
- Callbacks are deprecated; poll `claims/info`.
- Tracking/sharing link: **unverified** (the tracking-links page 404s; no `sharing_link` in the info example). Read `route_points[].sharing_link` if present, else none; see LIVE_CHECKS.

## Statuses

- Before pickup: `new`, `estimating`, `ready_for_approval`, `accepted`, `performer_lookup`, `performer_draft`, `performer_found`, `pickup_arrived`, `ready_for_pickup_confirmation`.
- Picked up: `pickuped`, `delivery_arrived`, `ready_for_delivery_confirmation`.
- Delivered: `delivered`, `delivered_finish`.
- Return: `returning`, `return_arrived`, `ready_for_return_confirmation`, `returned`, `returned_finish`.
- Cancelled: `cancelled`, `cancelled_with_payment`, `cancelled_by_taxi`, `cancelled_with_items_on_hands`.
- Errors: `estimating_failed`, `performer_not_found`, `failed`. (`pay_waiting` appears on the status page only.)
