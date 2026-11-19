# Live checks

Checks that need a real key, account or device. Agents add a row when a feature ships against a fake. The human runs them and ticks them off. None of these block the backlog.

| Feature | Needs | Check | Done |
|---|---|---|---|
| F-202 | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | `/start` answers in Telegram and the Mini App button opens the app | |
| F-103 | An Android phone (Chrome) and an iPhone (Safari or Telegram) over HTTPS | On `/admin/scan`, the camera reads an EAN-13 and a Code 128 label on both phones (native detector on Android, zxing on iOS); a USB scanner on a desktop fills the code and looks it up | |
| F-104 | An Android phone (Chrome) and an iPhone (Safari or Telegram) | On `/admin/products/<id>`, "Take photo" opens the rear camera, the photo uploads, and the thumb shows in the form and the product list | |
| F-111 | `TELEGRAM_BOT_TOKEN` and an owner with a linked Telegram account (after F-202/F-203) | Run "Run now" on the admin home alerts widget; the owner receives the low-stock and expiring summary in Telegram in their language, under 4096 chars; product names with `*`, `_`, `<` show literally (F-202 Telegram adapter sends plain text, no parse mode, unless it escapes names) | |
| F-112 | A phone and a tablet with a USB barcode scanner | On /staff/quick-sell: one-handed sale on the phone (sticky Complete reachable by thumb); on the tablet a USB scanner adds lines with focus anywhere on the page, including in the search field |  |
| F-201 | The production reverse proxy | Before go-live configure trusted proxy IPs (A-32) so per-IP limits see the customer IP; otherwise raise `auth.register_max_per_ip` — all customers behind one proxy IP share the sign-up limit (10/hour default) and the customer-ip login failure limit | |
| F-202 | real bot | Mini App opened from the reply-keyboard button receives initData with the user; if not, switch to an inline web_app button or setChatMenuButton | |
| F-203 | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `telegram.webapp_url` (https) | Open the Mini App from the real bot: sign-in works with real init data (incl. signature field), theme and BackButton work, reload inside Telegram keeps Telegram mode; on /staff/profile "Open the bot" → /start link_CODE links the staff account | |
| F-205 | The production reverse proxy | Customer search is limited per IP (catalog.search_max_per_minute, default 120). Behind a proxy without trusted IPs (A-32) all customers share one bucket; configure trusted proxies or raise the setting before go-live | |
| F-206 | production proxy | guest cart writes are limited per IP (cart.guest_writes_per_minute 120); behind an untrusted proxy or CGNAT all guests share one bucket — configure trusted proxies (A-32) or raise the setting | |
| F-207 | A phone (Android Chrome, iPhone Safari, Telegram) with location access, internet to the tile server | On /account/addresses/new the OpenStreetMap tiles load (check the tile server usage policy or set maps.tile_url to a provider), "Mening joylashuvim" centres on the phone location, a tap moves the pin; in the bot "Manzil yuborish" shares location and the contact button shares the own phone | |
| F-216 | `TELEGRAM_BOT_TOKEN`, a courier with linked Telegram | Assign an order: the courier gets the location pin and the card; the phone in the card is tappable to call; Olib ketdim → Yetkazdim / Muammo update the order | |
