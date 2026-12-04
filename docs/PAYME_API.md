# Payme Merchant API — reference for F-405

Read from developer.help.paycom.uz (Russian only) on 2026-12-05. "(inferred)" marks what the pages imply but do not state.

## Transport

- Payme calls our endpoint: JSON-RPC 2.0, HTTP POST, named params. Request `{method, params, id}`; response `{result, id}` or `{error, id}`. We always answer HTTP 200 (any other status is treated by Payme as -32400).
- Auth: `Authorization: Basic base64(login:password)`. Login is issued by Payme Business (setting `payments.payme_login`); password is the cashbox key (production `key` or sandbox `TEST_KEY`, secret `payments.payme_secret_key`). Wrong or missing auth → error -32504.
- Payme sends from 185.234.113.1–185.234.113.15. Payme retries CreateTransaction, PerformTransaction and CancelTransaction with the same params when a response is lost.
- Sandbox: https://test.paycom.uz (merchant id + TEST_KEY).

## Types

- Amount: positive integer in tiyin (1 so‘m = 100 tiyin, inferred from the checkout example `a=500` = 5 so‘m).
- Timestamp: 13-digit milliseconds. Payme transaction `id`: 24-char string.
- Account: merchant-defined object; ours is `{"order_id": "<order uuid>"}` (field name configured in the cashbox).

## Methods

| Method | params | result | errors |
|---|---|---|---|
| CheckPerformTransaction | amount, account | allow (bool) | -31001, -31050..-31099 |
| CreateTransaction | id, time, amount, account | create_time, transaction, state (receivers optional) | -31001, -31008, -31050..-31099 |
| PerformTransaction | id | transaction, perform_time, state | -31003, -31008, -31050..-31099 |
| CancelTransaction | id, reason | transaction, cancel_time, state | -31003, -31007 |
| CheckTransaction | id | create_time, perform_time, cancel_time, transaction, state, reason | -31003 |
| GetStatement | from, to | transactions[] {id, time, amount, account, create_time, perform_time, cancel_time, transaction, state, reason, receivers} | – |

Rules:
- Repeat CreateTransaction / PerformTransaction / CancelTransaction with the same `id` must return the same response as the first call.
- A CreateTransaction for a new `id` while the order already waits on another transaction → -31008 (sandbox page).
- A created transaction times out 12 h (43 200 000 ms) after its create time: it moves to state -1 with reason 4; performing it then → -31008.
- Cancel: state 1 → -1; state 2 → -2 (refund). -31007 when the order is fulfilled and cannot be cancelled. Real refunds are done in the Payme cabinet.
- GetStatement is mandatory: by create `time`, inclusive range, ascending, only successfully created transactions.
- Times we return (create_time, perform_time, cancel_time) are our ms timestamps; 0 when not set.

States: 1 created, 2 performed, -1 cancelled before perform, -2 cancelled after perform.
Reasons: 1 receivers not found, 2 debit error, 3 execution error, 4 timeout, 5 refund, 10 unknown.

## Errors

`{code, message: {ru, uz, en}, data}`. -32300 not POST, -32700 parse error, -32600 bad request fields, -32601 method not found (data = method), -32504 insufficient privileges, -32400 system error, -31001 wrong amount, -31003 transaction not found, -31007 cannot cancel (order fulfilled), -31008 operation not possible, -31050..-31099 account errors (data = account field, e.g. "order_id").

## Payment link

GET `https://checkout.paycom.uz/` + base64(`m=<merchant_id>;ac.order_id=<order id>;a=<amount tiyin>;l=<uz|ru|en>;c=<return url>`). Sandbox host `https://test.paycom.uz`.

## Not implemented / not read

SetFiscalData and fiscal `detail` (ИКПУ codes) — answered -32601 for now; ChangePassword is not in the method list. See LIVE_CHECKS.
