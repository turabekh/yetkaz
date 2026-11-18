# Live checks

Checks that need a real key, account or device. Agents add a row when a feature ships against a fake. The human runs them and ticks them off. None of these block the backlog.

| Feature | Needs | Check | Done |
|---|---|---|---|
| F-202 | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | `/start` answers in Telegram and the Mini App button opens the app | |
| F-103 | An Android phone (Chrome) and an iPhone (Safari or Telegram) over HTTPS | On `/admin/scan`, the camera reads an EAN-13 and a Code 128 label on both phones (native detector on Android, zxing on iOS); a USB scanner on a desktop fills the code and looks it up | |
| F-104 | An Android phone (Chrome) and an iPhone (Safari or Telegram) | On `/admin/products/<id>`, "Take photo" opens the rear camera, the photo uploads, and the thumb shows in the form and the product list | |
