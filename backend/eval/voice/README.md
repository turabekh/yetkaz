# Speech evaluation (`make stt-eval`)

Compares speech-to-text providers on the same recordings and runs every transcript through the
real rule parser and catalog matcher. Per provider it prints word error rate (WER), item recall
(expected products that ended `sure` on the right product), wrong-product rate (sure lines on a
product that was not asked for; the number that matters most), qty error rate (right product,
wrong quantity), average and p95 latency, and failures.

Columns: `sure` is the number of lines that ended `sure` (failed samples excluded).
Wrong-product rate = wrong sure lines / all sure lines, so a provider that is rarely sure can show
a low rate; compare wrong-product rate only between providers with reasonable item recall. Failed
samples are counted in `fail`, are excluded from WER, wrong-product, qty error and latency, and
still count in the item-recall denominator (a failure recalls nothing).

Providers: `fake` always runs (returns the reference transcript, so it measures the parser and
matcher only). `elevenlabs` and `aisha` run whenever `ELEVENLABS_API_KEY` / `AISHA_API_KEY` are
set in the `py` container environment. Those are paid calls on every run; use
`make stt-eval ARGS="--provider fake"` when you only want the parser and matcher. Keys are never
printed.

When `samples/real/manifest.json` exists, real providers get only the real recordings; the
placeholders go to `fake` only. With `--manifest` every provider gets exactly the manifests named.

```
make stt-eval
make stt-eval ARGS="--provider fake"
make stt-eval ARGS="--verbose"
make stt-eval ARGS="--provider aisha --limit 10 --json /tmp/r.json"
```

Exit code 0 means the harness ran (even with poor numbers); 2 means a bad argument, a bad manifest
or a missing file.

WER compares lowercased words with apostrophe variants unified, punctuation removed, `ё` folded to
`е`, and single number words mapped to digits with the parser's number tables ("ikki" = "2").
Compound numbers are not composed: "yigirma besh" becomes "20 5" and does not equal "25".

Matching is offline against the demo catalog (`app/seed_catalog.json`) with setting defaults
(`voice.match_sure`, `voice.match_gap`, ...) and an in-memory copy of Postgres `pg_trgm`
`word_similarity`; no aliases and no purchase history. Real recordings must therefore name demo
catalog products until a mode against the store database exists.

### How this differs from production

- Rule parser only; the LLM parser is never called.
- The language comes from the manifest, not from detection or the customer's locale.
- Hints are the whole demo catalog (uz and ru names), not the store's hint list.
- Latency excludes failed samples and measures one transcribe call.
- No retries: a provider error fails the sample.

## Placeholder samples

`samples/placeholder/*.ogg` are one-second synthetic tones, not speech. They prove the pipeline runs
end to end. Regenerate them with
`docker compose exec -T py uv run python -m eval.voice.make_placeholders`.
Real providers return no text for them; that is expected.

## Adding real recordings

1. Get consent from each speaker that the recording is kept for testing. Use staff, family or
   volunteers; do not use customer voice notes without asking them.
2. Record on a phone or send a voice note in Telegram and save it (Telegram Desktop: right click,
   Save as; the file is `.ogg` Opus). `.ogg`, `.opus`, `.webm`, `.m4a`, `.mp3` are accepted.
3. Speak like a customer: background noise of a street or kitchen, mixed Uzbek and Russian, number
   words ("ikki kilo", "bir yarim litr", "две пачки"), local product names.
4. Put the files in `samples/real/` (gitignored, never committed) named
   `<language>-<speaker initials>-<nn>.ogg`, for example `uz-ab-07.ogg`.
5. Write `samples/real/manifest.json` with the same shape as `manifest.json`, for example

   ```json
   [
     {
       "id": "uz-ab-07",
       "file": "uz-ab-07.ogg",
       "language": "uz",
       "transcript": "ikki kilo kartoshka bir yarim litr sut quyma",
       "items": [
         {"product": "Kartoshka", "qty": "2", "unit": "kg"},
         {"product": "Sut quyma", "qty": "1.5", "unit": "l"}
       ],
       "notes": "street noise, speaker AB"
     }
   ]
   ```

   Reference transcript rules: write exactly the words spoken, in the order spoken, in the script
   the speaker used (Uzbek in Latin, Russian in Cyrillic); write numbers as words the way they
   were said; leave out "uh" and false starts; no punctuation needed. `items` is what the customer
   meant, even when the words were unclear.

   `id`, `file` (relative to the manifest), `language` (`uz` or `ru`), `transcript` (exactly what
   was said), `items` (`product` = the catalog `name_uz`, `qty`, `unit` one of piece, kg, l, pack),
   `notes`. Products must exist in the demo catalog or the run stops with an error naming them.
6. `make stt-eval` picks the real manifest up automatically.

Collect 50 to 100 real recordings before choosing `voice.stt_provider` or tuning match thresholds.
Prefer the provider with the lowest wrong-product rate, then highest recall, then WER, then latency.
