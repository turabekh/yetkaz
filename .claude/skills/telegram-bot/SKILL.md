---
name: telegram-bot
description: Conventions for the Yetkaz Telegram bot - handler shape, texts, keyboards, callback data, roles, notifications, fakes for tests. Load before writing or reviewing anything under backend/app/bot or the Messenger port.
---

# Telegram bot

## Shape

```
bot/routers/   customer.py courier.py staff.py voice.py   thin handlers
bot/texts/     uz.py ru.py                                message templates
bot/keyboards.py                                           builders for inline and reply keyboards
bot/callbacks.py                                           short callback ids ↔ server-side payloads
core/.../service.py                                        all rules
infra/telegram/messenger.py                                Messenger port adapter
```

A handler: read the update, resolve the user and locale, call one service method, render the result. No queries and no rules in handlers.

## Messenger port

`send(chat_id, text, keyboard?)`, `edit(chat_id, message_id, text, keyboard?)`, `answer_callback(id, text?)`, `download(file_id) -> bytes`, `send_location(...)`. Core services that notify people depend on this port, not on aiogram. `FakeMessenger` records every call in `outbox`.

## Texts

- Uzbek (Latin) and Russian for every message. Polite form. Short sentences. Numbers with a space as thousands separator and "so‘m".
- Templates take named fields; status notification templates are settings so the owner can reword them.
- Lists of items: one line each, quantity first: `2 kg · Kartoshka — 12 000 so‘m`.

## Keyboards and callbacks

- Callback data is at most 64 bytes: send `<action>:<short id>` and keep the payload in `bot_callbacks` (expires after 24 hours).
- Every callback handler is idempotent: a second tap answers "already done" and changes nothing.
- Edit the original message after a tap so stale buttons disappear.
- Main menu (reply keyboard): open shop (Mini App), my orders, help. Voice and text need no button; any voice note or list is treated as an order attempt.

## Roles

One bot. `/start` with a staff link code attaches the Telegram account to a staff user. Couriers get job cards; operators get alerts for `needs_operator` requests; the owner gets the daily stock summary. Customers are everyone else.

## Courier job card

Order number, customer name and phone (tap to call), landmark, amount to collect, location message, buttons: Picked up → Delivered / Problem. "Problem" asks for one of: no answer, wrong address, refused, other.

## Running

Long polling in dev when `TELEGRAM_BOT_TOKEN` is set; idle otherwise. Webhook mode is configured in the deploy feature. The Mini App button URL comes from setting `telegram.webapp_url`.

## Tests

Build `Update` objects by hand (helpers in `tests/bot/builders.py`), feed them to the dispatcher, assert on `FakeMessenger.outbox` and on the database. Cover: first start, language switch, unknown text, double-tap on a callback, a user with two roles.
