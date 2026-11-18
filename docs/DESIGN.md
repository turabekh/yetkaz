# Design

The look in one line: a calm, practical shop tool. Green for "go", burnt orange for "needs a person", large type, large targets, very few words.

Reference layouts are in `docs/design/artboards/` (one file per screen). They are the source for spacing, sizes and hierarchy. `docs/design/tokens.css` is the source for every colour, size and radius. If the two disagree, tokens win and the artboard is out of date.

## 1. Principles

1. **The microphone is the front door.** On the customer home it is the largest element on screen.
2. **One decision per screen.** A screen has one primary action, fixed at the bottom, full width.
3. **Show, then ask.** Propose a cart, a substitute, an address; let the person confirm with one tap.
4. **Readable at arm's length.** Customers hold a phone in sunlight; pickers glance while carrying a basket.
5. **Words people say.** Labels use the words shoppers and shop staff use in Andijon, not system terms.
6. **Dense where people work all day.** Operator, inventory and admin screens are compact tables, not cards.

## 2. Colour

| Token | Light | Use |
|---|---|---|
| `--ground` | #F3F5F2 | page background |
| `--surface` | #FFFFFF | cards, sheets, table rows |
| `--ink` | #13201B | text |
| `--ink-2` | #4A5953 | secondary text, labels |
| `--line` | #DCE3DE | dividers, input borders |
| `--primary` | #0B6E4F | primary buttons, microphone, selected, done |
| `--primary-tint` | #E3F2EC | selected backgrounds, done pills |
| `--attention` | #B4530A | needs a person: operator queue, substitutions, low stock |
| `--attention-tint` | #FDEFDD | background for the above |
| `--info` | #1D5FA8 | in progress, links, neutral notices |
| `--danger` | #B3261E | out of stock, cancel, errors, destructive |

Rules:

- Text on `--primary`, `--attention`, `--info`, `--danger` is white. All pass 4.5:1.
- A state is never colour alone. Pills carry an icon or a word: "Bor", "Kam qoldi", "Tugagan".
- At most one primary-coloured button per screen.
- Dark values are in `tokens.css` under `[data-theme="dark"]`.

## 3. Type

Manrope, bundled with the app (Latin and Cyrillic). Tabular numerals wherever numbers line up (prices, quantities, tables).

| Token | Size / line | Weight | Use |
|---|---|---|---|
| `--text-3xl` | 32 / 38 | 800 | order total on confirm, big numbers on dashboards |
| `--text-2xl` | 26 / 32 | 700 | screen titles on phone |
| `--text-xl` | 20 / 26 | 700 | section titles, product name on detail |
| `--text-lg` | 17 / 24 | 600 | list item names, buttons |
| `--text-md` | 15 / 22 | 400–500 | body, table cells |
| `--text-sm` | 13 / 18 | 500 | labels, meta |
| `--text-xs` | 12 / 16 | 600 | pill text, table headers (uppercase off) |

Customer screens never go below 13 px. Prices are 600 weight.

## 4. Space and shape

- 4 px grid. Screen padding 16 px on phone, 24 px on desktop.
- Cards: radius 16, 1 px `--line` border, no shadow in lists; `--shadow-2` only for sheets and the floating cart bar.
- Buttons: height 48 (56 for the bottom primary), radius 12. Pills: radius 999, height 24–28.
- The microphone button is a 72 px circle.

## 5. Components

| Component | Notes |
|---|---|
| `AppButton` | variants primary, secondary (outline), quiet (text), danger; sizes md 48, lg 56; loading state replaces the label with a spinner and keeps the width |
| `AppCard` | surface, radius 16, optional header row |
| `QtyStepper` | minus, value with unit, plus; 48 px buttons; steps by product step (1, 0.5 kg); long-press repeats; at zero the minus becomes remove |
| `StatusPill` | tone done, info, attention, danger, neutral; always icon + word |
| `MoneyText` | "12 000 so‘m"; space thousands separator; tabular numerals |
| `MicButton` | idle, recording (pulsing ring + timer), sending, error; hold to record, slide away to cancel |
| `EmptyState` | one line of text and one action |
| `ProductCard` | photo 1:1, name (2 lines max), price per unit, availability pill, stepper or add button |
| `PickLine` | shelf code, name, requested quantity, big check button; swipe or secondary button for "not found" |
| `CartProposal` | the voice order result: lines, choice chips, totals, confirm |
| `DataTable` | admin tables: sticky header, row height 44, numeric columns right-aligned, horizontal scroll inside its own box on narrow screens |
| `SettingRow` | label, description, typed control, default, last change, reset |

## 6. Phone screens

Artboards: `Main` (voice order in Telegram), `Home`, `Cart`, `Picker`.

**Voice order in Telegram (`Main.dc.html`).** The bot's reply to a voice note is one message: the list it understood, a question with up to three choices where it was unsure, the totals, and three buttons. Confirm is first and widest.

**Customer home (`Home.dc.html`).** Top: store name and delivery address. Then the microphone block with one sentence of instruction. Search. "Yana buyurtma" (buy again) as a horizontal row. Categories as a two-column grid of large tiles. A floating cart bar appears when the cart has items.

**Cart and checkout (`Cart.dc.html`).** Lines with steppers. Address card with landmark. Substitution preference as three radio rows. Payment as two radio rows. Totals. Bottom primary: "Buyurtma berish" with the total.

**Picker (`Picker.dc.html`).** Header: order number, customer first name, promised time, progress "4 / 9". Lines grouped by shelf zone, each a 64 px row with a large check target. Weighed lines open a number pad for the actual weight. "Topilmadi" (not found) leads to substitute or out. Bottom primary: "Yig‘ildi" when all lines are resolved.

Phone rules: bottom primary bar respects the safe area; lists scroll under it; no hamburger menus on customer screens; back is always top-left.

## 7. Desktop screens

Artboards: `Operator`, `Stock`, `DevProgress`, `Settings`.

Admin layout: a 220 px side menu (stacks on top at phone width), a page header with title and primary action, content on `--ground`.

**Operator console (`Operator.dc.html`).** Left: queue of voice requests with age; orange when older than two minutes. Centre: audio player, transcript, parsed lines with the candidate chosen and alternatives. Right: product search and the cart being built. Primary: "Mijozga yuborish" (send to customer).

**Stock (`Stock.dc.html`).** Summary tiles (products, low, out, stock value), filter chips, then the table: product, shelf, on hand, reserved, available, threshold, value, status. Row action opens the movement history. Primary: "Qabul qilish" (receive stock).

**Dev progress (`DevProgress.dc.html`).** Phase bars, the feature in progress with its acceptance checklist, blocked features with their questions, recent subagent runs, last verify.

**Settings and flags (`Settings.dc.html`).** Search, group list, setting rows with typed controls, defaults and last change; a flags panel with toggles.

## 8. Voice states

| State | Customer sees |
|---|---|
| Recording | pulsing ring, timer, "Qo‘yib yuborsangiz jo‘natiladi" |
| Received | "Eshitdim, bir daqiqa…" within 2 seconds |
| Proposal | the cart message with Confirm |
| Unsure about an item | a question with up to three choices |
| Sent to operator | "Operator buyurtmangizni tekshiryapti" and nothing to do |
| Could not hear | "Yaxshi eshitilmadi. Yana bir marta ayting yoki yozib yuboring." |

## 9. Copy

- Uzbek first (Latin), polite "siz", short. Russian mirrors it.
- Buttons are verbs: "Tasdiqlash", "O‘zgartirish", "Buyurtma berish", "Yig‘ildi".
- Money: "12 000 so‘m". Weight: "1,5 kg". Time: "14:30".
- Errors say what to do next, not what went wrong inside.
- The store's name appears as `[Do‘kon nomi]` until the owner sets it.

## 10. Accessibility

Targets ≥ 48 px. Text contrast ≥ 4.5:1 including grey labels. Focus rings visible on every control. Real buttons and inputs with labels. Motion is short (150–200 ms) and stops when the system asks for reduced motion.

## 11. Telegram Mini App

Keep the brand palette. Follow Telegram's light or dark setting by switching `data-theme`. Hide the app's own top bar and use Telegram's back and main buttons where they exist; the bottom primary bar becomes Telegram's main button.
