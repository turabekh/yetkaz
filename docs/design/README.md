# Design reference

- `tokens.css`: every colour, size, radius and shadow, light and dark. The frontend maps these to Quasar variables and CSS custom properties in F-005.
- `artboards/`: one file per screen, the layout reference for builders. Read them as markup: the inline styles carry the exact spacing, sizes and colours. They are rendered on the design canvas, not standalone.

Canvas (rendered, editable): https://claude.ai/artifact/84Xtmenjk4fayJuofze7Z4

| Artboard | Screen | Built by |
|---|---|---|
| `Main.dc.html` | Voice order in Telegram: the cart proposal message | F-305 |
| `Home.dc.html` | Customer home, Mini App and PWA | F-204, F-309 |
| `Cart.dc.html` | Cart and checkout | F-206, F-209 |
| `Picker.dc.html` | Picker pick list | F-212, F-213, F-214 |
| `Operator.dc.html` | Operator console for voice orders | F-306 |
| `Stock.dc.html` | Inventory stock overview | F-110 |
| `DevProgress.dc.html` | Admin dev page, progress tab | F-013 |
| `Settings.dc.html` | Admin settings, feature flags, impersonation banner | F-009, F-010, F-012 |

Sample names, prices and counts in the artboards are illustrations. `[Do‘kon nomi]` and other bracketed text are placeholders for values the store sets.

Screens without an artboard follow `docs/DESIGN.md` sections 5 to 7 and reuse the nearest artboard's patterns: phone screens copy `Cart` (header, cards, bottom primary bar); desktop screens copy `Stock` (side menu, header with actions, summary tiles, table).
