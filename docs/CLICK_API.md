# Click (click.uz) SHOP API — reference for F-404

docs.click.uz renders client-side and could not be read on 2026-12-04. This contract comes from Click's own SDK code on GitHub (github.com/click-llc: click-integration-django `click/views.py`, `click/utils.py`; click-integration-php `click/models/BasicPaymentsErrors.php`, `Payments.php`; woocommerce-clickuz-gateway `include/class-wc-gateway-clickuz.php`). Items marked (unverified) must be confirmed in LIVE_CHECKS.

## Payment link

`https://my.click.uz/services/pay?service_id=..&merchant_id=..&merchant_user_id=..&amount=..&transaction_param=..&return_url=..`

- `amount`: integer, no decimals (so‘m).
- `transaction_param`: our order reference; Click sends it back as `merchant_trans_id`.
- No signature on the link.

## Callbacks (Click → us), form-encoded POST

Fields: `click_trans_id`, `service_id`, `click_paydoc_id`, `merchant_trans_id`, `amount`, `action` (0 = Prepare, 1 = Complete), `error`, `error_note`, `sign_time` (`YYYY-MM-DD HH:mm:ss`), `sign_string`; Complete also has `merchant_prepare_id`.

`sign_string = md5(click_trans_id + service_id + SECRET_KEY + merchant_trans_id + (merchant_prepare_id if action == 1 else "") + amount + action + sign_time)` — `amount` exactly as posted (string), hex lowercase.

Response JSON:
- Prepare: `click_trans_id`, `merchant_trans_id`, `merchant_prepare_id`, `error`, `error_note`.
- Complete: `click_trans_id`, `merchant_trans_id`, `merchant_confirm_id`, `error`, `error_note`.

`merchant_prepare_id` is an id we issue at Prepare and Click echoes at Complete (the PHP SDK uses its payment row id; the Django SDK echoes the order id). We issue our own integer id (unverified which form Click requires; integer works for both).

Complete with `error < 0` means the payment failed/was cancelled on Click's side: mark our transaction cancelled and answer `-9`. Exception: Complete with `error < 0` for a transaction we already completed answers `-4` (already paid) and leaves the payment in place.

## Error codes

| code | meaning |
|---|---|
| 0 | Success |
| -1 | SIGN CHECK FAILED |
| -2 | Incorrect parameter amount |
| -3 | Action not found |
| -4 | Already paid |
| -5 | User/order does not exist |
| -6 | Transaction does not exist |
| -7 | Failed to update (unverified; not in SDKs) |
| -8 | Error in request from click (missing fields) |
| -9 | Transaction cancelled |

## Merchant API (not used in F-404)

Base `https://api.click.uz/v2/merchant/`, header `Auth: <merchant_user_id>:<sha1(timestamp + secret_key)>:<timestamp>`, JSON. Status-by-merchant_trans_id path unverified.

## Not documented in sources read

Callback source IPs, timeouts, retry policy (unverified).
