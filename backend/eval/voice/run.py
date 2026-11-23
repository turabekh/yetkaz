import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from app.core.catalog.entities import Product
from app.core.clock import SystemClock
from app.core.errors import DomainError
from app.core.voice.matching import CatalogMatcher
from app.core.voice.parsing import ParseContext, RuleOrderParser
from app.core.voice.stt import SpeechToText
from app.infra.audio.ffmpeg import FfmpegAudioConverter
from app.seed import load_demo_catalog
from eval.voice.catalog import (
    EVAL_STORE,
    AllInStock,
    MemoryCandidateRepo,
    RegistryDefaults,
    demo_products,
)
from eval.voice.manifest import (
    MANIFEST_PATH,
    REAL_MANIFEST_PATH,
    ManifestError,
    Sample,
    load_manifest,
)
from eval.voice.metrics import ProviderReport, SampleResult, SureLine, word_errors
from eval.voice.providers import PROVIDER_NAMES, ReferenceSpeechToText, build_providers

HARNESS_ERROR = 2


def offline_matcher(products: list[Product]) -> CatalogMatcher:
    return CatalogMatcher(
        repo=MemoryCandidateRepo(products),
        inventory=AllInStock(),
        settings=RegistryDefaults(),
        clock=SystemClock(),
    )


async def run_sample(
    provider: SpeechToText,
    sample: Sample,
    matcher: CatalogMatcher,
    names: dict[str, str],
    hints: list[str],
) -> SampleResult:
    result = SampleResult(sample.id, provider.name, sample.items)
    if isinstance(provider, ReferenceSpeechToText):
        provider.use(sample.transcript)
    audio = sample.path.read_bytes()
    started = time.perf_counter()
    try:
        transcript = await provider.transcribe(audio, sample.mime, hints, sample.language)
    except DomainError as error:
        result.error = f"{error.code}: {error.message}"
        return result
    except Exception as error:
        result.error = f"{type(error).__name__}: {error}"
        return result
    result.latency_ms = (time.perf_counter() - started) * 1000
    result.transcript = transcript.text
    result.word_errors, result.reference_words = word_errors(sample.transcript, transcript.text)
    parsed = RuleOrderParser().parse_text(transcript.text, ParseContext(language=sample.language))
    matched = await matcher.match(EVAL_STORE, None, parsed, None)
    result.sure = tuple(
        SureLine(names[line.chosen], line.qty)
        for line in matched.lines
        if line.status == "sure" and line.chosen is not None and line.qty is not None
    )
    return result


@dataclass(frozen=True)
class SampleSets:
    every: list[Sample]
    for_real_providers: list[Sample]

    def for_provider(self, provider: SpeechToText) -> list[Sample]:
        if isinstance(provider, ReferenceSpeechToText):
            return self.every
        return self.for_real_providers


async def evaluate(
    providers: list[SpeechToText], sets: SampleSets, products: list[Product]
) -> list[ProviderReport]:
    matcher = offline_matcher(products)
    names = {p.id: p.name_uz for p in products}
    hints = [p.name_uz for p in products] + [p.name_ru for p in products]
    reports: list[ProviderReport] = []
    for provider in providers:
        report = ProviderReport(provider.name)
        for sample in sets.for_provider(provider):
            report.results.append(await run_sample(provider, sample, matcher, names, hints))
        reports.append(report)
    return reports


COLUMNS = (
    ("provider", "provider", "{}"),
    ("samples", "samples", "{}"),
    ("fail", "failures", "{}"),
    ("sure", "sure_lines", "{}"),
    ("WER", "wer", "{:.1%}"),
    ("item recall", "item_recall", "{:.1%}"),
    ("wrong product", "wrong_product_rate", "{:.1%}"),
    ("qty error", "qty_error_rate", "{:.1%}"),
    ("latency avg ms", "latency_avg_ms", "{:.0f}"),
    ("latency p95 ms", "latency_p95_ms", "{:.0f}"),
)


ALWAYS_SHOWN = frozenset({"provider", "samples", "failures", "sure_lines"})
NO_RESULT = "-"


def render(reports: list[ProviderReport], verbose: bool) -> str:
    rows = [[title for title, _, _ in COLUMNS]]
    for report in reports:
        summary = report.summary()
        measured = summary["failures"] < summary["samples"]
        rows.append(
            [
                fmt.format(summary[key]) if measured or key in ALWAYS_SHOWN else NO_RESULT
                for _, key, fmt in COLUMNS
            ]
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(COLUMNS))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)) for row in rows]
    if verbose:
        for report in reports:
            lines.append("")
            lines.append(f"[{report.provider}]")
            for r in report.results:
                if r.error:
                    lines.append(f"  {r.sample_id}: FAILED {r.error}")
                    continue
                sure = ", ".join(f"{s.qty.normalize():f} {s.product}" for s in r.sure) or "-"
                lines.append(
                    f"  {r.sample_id}: wer {r.word_errors}/{r.reference_words} "
                    f"recall {r.recalled}/{len(r.expected)} wrong {r.wrong} "
                    f"{r.latency_ms:.0f} ms | {r.transcript!r} -> {sure}"
                )
    return "\n".join(lines)


def report_json(reports: list[ProviderReport]) -> dict:
    return {
        "providers": [
            {
                **report.summary(),
                "results": [
                    {
                        **{k: v for k, v in asdict(r).items() if k not in ("expected", "sure")},
                        "expected": [
                            {"product": e.product, "qty": str(e.qty), "unit": e.unit}
                            for e in r.expected
                        ],
                        "sure": [{"product": s.product, "qty": str(s.qty)} for s in r.sure],
                    }
                    for r in report.results
                ],
            }
            for report in reports
        ]
    }


def positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="make stt-eval")
    parser.add_argument("--provider", action="append", choices=PROVIDER_NAMES)
    parser.add_argument("--manifest", type=Path, action="append")
    parser.add_argument("--limit", type=positive_int)
    parser.add_argument("--json", type=Path, dest="json_path")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def load_sets(
    chosen: list[Path] | None, known: frozenset[str], limit: int | None, real_path: Path
) -> SampleSets:
    if chosen:
        every = [s for path in chosen for s in load_manifest(path, known)][:limit]
        return SampleSets(every, every)
    placeholders = load_manifest(MANIFEST_PATH, known)
    if not real_path.is_file():
        return SampleSets(placeholders[:limit], placeholders[:limit])
    real = load_manifest(real_path, known)[:limit]
    return SampleSets([*placeholders[:limit], *real], real)


def main(
    argv: list[str] | None = None,
    environ: dict[str, str] | None = None,
    real_path: Path = REAL_MANIFEST_PATH,
) -> int:
    args = arguments(argv)
    products = demo_products(load_demo_catalog())
    known = frozenset(p.name_uz for p in products)
    try:
        sets = load_sets(args.manifest, known, args.limit, real_path)
    except ManifestError as error:
        print(f"stt-eval: {error}", file=sys.stderr)
        return HARNESS_ERROR
    converter = FfmpegAudioConverter()
    providers, skipped = build_providers(
        args.provider, os.environ if environ is None else environ, converter
    )
    for reason in skipped:
        print(f"stt-eval: skipped {reason}", file=sys.stderr)
    print(
        f"stt-eval: {len(sets.every)} samples ({len(sets.for_real_providers)} for real providers), "
        f"providers: {', '.join(p.name for p in providers)}"
    )
    reports = asyncio.run(evaluate(providers, sets, products))
    print(render(reports, args.verbose))
    if args.json_path:
        args.json_path.write_text(json.dumps(report_json(reports), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
