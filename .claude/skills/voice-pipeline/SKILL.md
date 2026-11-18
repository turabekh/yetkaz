---
name: voice-pipeline
description: How voice and text orders are processed in Yetkaz - intake, speech-to-text port, Uzbek and Russian parsing, catalog matching, scoring, routing to cart proposal or operator, alias learning, evaluation. Load before any work under core/voice or its adapters. docs/VOICE.md is the contract.
---

# Voice pipeline

Read `docs/VOICE.md` first. This skill covers how to build it.

## Modules

```
core/voice/intake.py     create request, enqueue job
core/voice/normalize.py  text normalisation shared by parser, matcher, search
core/voice/numbers.py    number words and fractions, uz and ru (data tables)
core/voice/units.py      unit words and their canonical unit
core/voice/parser.py     RuleParser; OrderParser port for the LLM
core/voice/matcher.py    candidates and scores
core/voice/router.py     sure / choice / unknown → propose or operator
core/voice/aliases.py    learn from operator fixes
infra/stt/               fake.py elevenlabs.py aisha.py
infra/llm/               fake.py anthropic.py
```

## Normalisation

Lowercase; map ʻ ‘ ’ ` and ' to one apostrophe and also index a variant with none ("yog'" and "yog"); map Uzbek Cyrillic letters to Latin; collapse spaces; strip polite filler ("iltimos", "пожалуйста", "kerak", "нужно", "olib keling"). Use the same function when building `products.search_text`.

## Parsing

- Split on commas, "va", "и", "yana", "ещё", and pauses the transcript marks.
- Quantity patterns: digit or number word + unit ("ikki kilo", "2 kg", "bir yarim litr", "пол кило", "yarim kilo"), counted forms ("to‘rtta non", "две пачки"), bare item (quantity 1 in the product's unit).
- Units map to canonical `kg`, `l`, `piece`, `pack`; grams and millilitres convert.
- Keep the raw phrase on every parsed item; the operator and alias learning need it.
- All number and unit words live in data tables with one table-driven test each (at least 40 phrases across uz and ru).

## Matching and scoring

Candidate sources in priority order: this customer's purchase history, learned and manual aliases, trigram similarity on `search_text`. Combine into one score in [0, 1]; a history hit boosts, a unit mismatch (asked in litres, product sold by piece) penalises. Thresholds are settings: `voice.match_sure`, `voice.match_gap`, `voice.auto_threshold`.

Prefer a `choice` over a wrong `sure`. A wrong product in the cart costs more than one extra tap.

## Adapters

- `SpeechToText.transcribe(audio: bytes, mime: str, hints: list[str]) -> Transcript`. Convert OGG/Opus with ffmpeg inside the container when a provider needs another format.
- Write real adapters from the provider's current documentation. Timeouts and one retry. On any failure the request goes to the operator; the customer is never left without an answer.
- `fake` adapters are deterministic and driven by the test.

## The confirm rule

`voice_requests` → cart proposal → customer taps Confirm → order. There is no code path from a request to an order that skips the tap. Keep a test that fails if one appears.

## Operator fixes teach

When an operator maps a phrase to a product, upsert `product_aliases(text=normalised phrase, product, source=learned)` and increment `hits`. The matcher reads aliases on the next request.

## Evaluation

`make stt-eval` reads `backend/eval/voice/manifest.json` (`audio`, `expected_items`). Report per provider: word error rate, item recall, wrong-product rate, latency. Never tune thresholds on fewer than 50 real recordings.
