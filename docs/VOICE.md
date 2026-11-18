# Voice ordering contract

## Pipeline

```
voice note ─► intake ─► transcribe ─► parse ─► match ─► score ─► propose | operator
```

1. **Intake.** The bot receives a voice message (OGG/Opus). It stores the file through `FileStorage`, creates a `voice_requests` row with status `received`, replies with an acknowledgement, and queues a `voice.process` job. Limits: `voice.max_seconds` (default 120). Longer notes get a polite "please send a shorter message".
2. **Transcribe.** `SpeechToText.transcribe(audio, hints) -> Transcript(text, language, confidence?)`. `hints` are the top product names and this customer's aliases, for providers that accept vocabulary.
3. **Parse.** `OrderParser.parse(text, context) -> list[RequestedItem(phrase, qty, unit, note)]` plus an `intent`: `order`, `add`, `remove`, `question`, `other`. The trigram parser handles number words and units in Uzbek and Russian ("ikki kilo", "bir litr", "to‘rtta", "yarim kilo", "пол кило", "две пачки"). The LLM parser is used when `voice.llm_provider` is not `fake`.
4. **Match.** For each requested item, candidates come from, in order: this customer's past purchases, `product_aliases`, trigram similarity on `search_text`. Each candidate has a score from 0 to 1.
5. **Score.** A line is `sure` if the top score ≥ `voice.match_sure` (default 0.80) and the gap to the second ≥ 0.15; `choice` if 2–3 candidates are close; `unknown` otherwise. The request confidence is the share of `sure` lines weighted by transcript confidence.
6. **Route.**
   - All lines `sure` or `choice` and confidence ≥ `voice.auto_threshold` (default 0.70): send the cart proposal to the customer.
   - Otherwise: status `needs_operator`, tell the customer an operator is checking, show it in the operator console.
   - Intent `question` or `other`: forward to the operator as a chat message.

## Cart proposal message

One message, edited in place as the customer taps:

- A line per item: name, quantity and unit, line price.
- `choice` lines show up to three buttons with name and price.
- Footer: subtotal, delivery fee, total.
- Buttons: Confirm, Edit (opens the Mini App cart), Cancel.

The customer can send another voice note or text while a proposal is open; it is parsed as `add` or `remove` against the open cart.

## Operator console

A queue of `needs_operator` requests, oldest first, with an age indicator. Each shows the audio player, the transcript, the parsed lines with candidates, and a product search to fix or add lines. "Send to customer" turns it into a normal cart proposal. Every operator fix of a phrase to a product writes or strengthens a `product_aliases` row (`source = learned`, `hits += 1`).

Target: an operator resolves a request in under 60 seconds.

## Text orders

A typed list goes through the same pipeline from the Parse step.

## Privacy and retention

Audio is deleted after `voice.retention_days` (default 30) by a daily job. Transcripts stay with the request.

## Evaluation (`make stt-eval`)

`backend/eval/voice/` holds a manifest of audio files with the expected items. The command runs every configured provider over the set and prints, per provider: word error rate, item recall (expected products that ended `sure` on the right product), wrong-product rate, and average latency. Wrong-product rate matters most: a wrong item in the cart is worse than a question.

The set ships with a handful of synthetic placeholders so the command runs. Real recordings from Andijon customers (dialect, Russian mixed in, brand names) must be added by the owner before a provider is chosen.

## Defaults when no keys exist

`voice.stt_provider = fake`: every voice note goes to the operator, who listens and builds the cart. The feature is still usable on day one.
