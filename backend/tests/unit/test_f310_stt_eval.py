import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.voice.fakes import FakeAudioConverter, FakeSpeechToText
from app.core.voice.stt import Transcript
from app.seed import load_demo_catalog
from eval.voice.catalog import demo_products, word_similarity
from eval.voice.make_placeholders import main as make_placeholders_main
from eval.voice.make_placeholders import placeholder_target
from eval.voice.manifest import MANIFEST_PATH, ManifestError, load_manifest
from eval.voice.metrics import (
    ExpectedItem,
    ProviderReport,
    SampleResult,
    SureLine,
    word_error_rate,
)
from eval.voice.providers import ReferenceSpeechToText, build_providers, configured_providers
from eval.voice.run import SampleSets, evaluate, load_sets, main, render

WER_CASES = [
    ("ikki kilo kartoshka", "ikki kilo kartoshka", 0.0),
    ("ikki kilo kartoshka", "Ikki kilo, kartoshka.", 0.0),
    ("yog' bering", "yog\u02bb bering", 0.0),
    ("ikki kilo kartoshka", "ikki kartoshka", 1 / 3),
    ("ikki kilo kartoshka", "uch kilo kartoshka", 1 / 3),
    ("bir non", "bir non va sut", 1.0),
    ("два кило", "два кило", 0.0),
    ("a b c d", "", 1.0),
    ("", "", 0.0),
]


@pytest.mark.parametrize(("reference", "hypothesis", "expected"), WER_CASES)
def test_word_error_rate(reference, hypothesis, expected):
    assert word_error_rate(reference, hypothesis) == pytest.approx(expected)


def item(name, qty="1"):
    return ExpectedItem(name, Decimal(qty), "kg")


def test_report_aggregates_recall_wrong_product_qty_and_latency():
    report = ProviderReport("x")
    report.results = [
        SampleResult(
            "a",
            "x",
            (item("Kartoshka", "2"), item("Piyoz")),
            "t",
            1,
            4,
            100.0,
            (SureLine("Kartoshka", Decimal("2")), SureLine("Sabzi", Decimal("1"))),
        ),
        SampleResult(
            "b", "x", (item("Banan", "2"),), "t", 0, 4, 300.0, (SureLine("Banan", Decimal("1")),)
        ),
        SampleResult("c", "x", (item("Shakar"),), error="voice.stt_rejected: no text"),
    ]
    summary = report.summary()
    assert summary["failures"] == 1
    assert summary["wer"] == pytest.approx(1 / 8)
    assert summary["item_recall"] == pytest.approx(2 / 4)
    assert report.wrong_product_rate == pytest.approx(1 / 3)
    assert summary["qty_error_rate"] == pytest.approx(1 / 2)
    assert summary["latency_avg_ms"] == pytest.approx(200.0)


def write_manifest(tmp_path: Path, sample: dict) -> Path:
    (tmp_path / "a.ogg").write_bytes(b"x")
    path = tmp_path / "manifest.json"
    base = {
        "id": "s1",
        "file": "a.ogg",
        "language": "uz",
        "transcript": "bir kilo shakar",
        "items": [{"product": "Shakar", "qty": "1", "unit": "kg"}],
    }
    path.write_text(json.dumps([{**base, **sample}]), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"file": "missing.ogg"}, "missing file"),
        ({"items": [{"product": "Shakar", "qty": "1", "unit": "gram"}]}, "bad unit"),
        ({"items": [{"product": "Ananas", "qty": "1", "unit": "kg"}]}, "unknown product"),
        ({"language": "en"}, "language"),
        ({"items": [{"product": "Shakar", "qty": "-1", "unit": "kg"}]}, "bad qty"),
    ],
)
def test_manifest_validation_names_the_problem(tmp_path, change, message):
    with pytest.raises(ManifestError, match=message):
        load_manifest(write_manifest(tmp_path, change), frozenset({"Shakar"}))


def test_valid_manifest_loads(tmp_path):
    samples = load_manifest(write_manifest(tmp_path, {}), frozenset({"Shakar"}))
    assert samples[0].items == (ExpectedItem("Shakar", Decimal("1.000"), "kg"),)
    assert samples[0].mime == "audio/ogg"


def test_providers_are_chosen_by_key_presence():
    assert configured_providers({}) == ["fake"]
    assert configured_providers({"AISHA_API_KEY": "  "}) == ["fake"]
    env = {"AISHA_API_KEY": "k1", "ELEVENLABS_API_KEY": "k2"}
    assert configured_providers(env) == ["fake", "elevenlabs", "aisha"]


def test_real_providers_are_built_with_their_key_and_skipped_without_one():
    seen: list[str] = []

    def fake_builder(key, converter):
        seen.append(key)
        return FakeSpeechToText(name="aisha")

    built, skipped = build_providers(
        ["aisha", "elevenlabs"],
        {"AISHA_API_KEY": "secret"},
        FakeAudioConverter(),
        {"aisha": fake_builder, "elevenlabs": fake_builder},
    )
    assert [p.name for p in built] == ["aisha"]
    assert seen == ["secret"]
    assert skipped == ["elevenlabs: ELEVENLABS_API_KEY is not set"]
    assert all("secret" not in reason for reason in skipped)


def test_placeholders_ship_with_the_manifest():
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert len(data) >= 6
    assert all((MANIFEST_PATH.parent / s["file"]).is_file() for s in data)
    assert (MANIFEST_PATH.parent / "README.md").is_file()


def test_end_to_end_on_placeholders_with_fake_provider(capsys, tmp_path):
    out = tmp_path / "r.json"
    assert (
        main(["--manifest", str(MANIFEST_PATH), "--json", str(out), "--verbose"], environ={}) == 0
    )
    printed = capsys.readouterr().out
    for column in ("WER", "item recall", "wrong product", "latency avg ms"):
        assert column in printed
    [fake] = json.loads(out.read_text(encoding="utf-8"))["providers"]
    assert fake["provider"] == "fake"
    assert fake["failures"] == 0
    assert fake["wer"] == 0
    assert fake["item_recall"] == 1
    assert fake["wrong_product_rate"] == 0


def test_bad_manifest_exits_with_harness_error(tmp_path):
    path = tmp_path / "m.json"
    path.write_text("{", encoding="utf-8")
    assert main(["--manifest", str(path)], environ={}) == 2


def test_provider_with_only_failures_shows_no_metrics():
    report = ProviderReport("down")
    report.results = [SampleResult("c", "down", (item("Shakar"),), error="voice.stt_rejected")]
    row = render([report], verbose=False).splitlines()[1].split()
    assert row[:4] == ["down", "1", "1", "0"]
    assert row[4:] == ["-"] * 6


SIMILARITY_CASES = [
    ("word", "two words", "0.8"),
    ("картофеля", "kartoshka картофель", "0.8"),
    ("моркови", "sabzi морковь", "0.75"),
    ("помидоров", "pomidor помидоры", "0.7"),
    ("kartoshka", "kartoshka картофель", "1"),
    ("", "kartoshka", "0"),
]


@pytest.mark.parametrize(("query", "target", "expected"), SIMILARITY_CASES)
def test_word_similarity_matches_postgres_pg_trgm(query, target, expected):
    assert word_similarity(query, target) == Decimal(expected)


NUMBER_WER_CASES = [
    ("ikki kilo", "2 kilo", 0.0),
    ("uch non", "3 non", 0.0),
    ("ещё молоко", "еще молоко", 0.0),
    ("ёлка", "елка", 0.0),
    ("ikki kilo", "3 kilo", 0.5),
]


@pytest.mark.parametrize(("reference", "hypothesis", "expected"), NUMBER_WER_CASES)
def test_word_error_rate_folds_yo_and_number_words(reference, hypothesis, expected):
    assert word_error_rate(reference, hypothesis) == pytest.approx(expected)


class BrokenThenFine:
    def __init__(self, converter):
        self.name = "flaky"
        self.calls = 0

    async def transcribe(self, audio, mime, hints, language):
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("provider timed out")
        return Transcript("bir kilo shakar", language, None, self.name)


def test_a_failing_sample_is_counted_and_the_run_continues(tmp_path):
    path = write_manifest(tmp_path, {})
    first = load_manifest(path, frozenset({"Shakar"}))[0]
    second = replace(first, id="s2")
    products = demo_products(load_demo_catalog())
    provider = BrokenThenFine(FakeAudioConverter())
    sets = SampleSets([first, second], [first, second])
    [report] = asyncio.run(evaluate([provider], sets, products))
    assert [r.error is None for r in report.results] == [False, True]
    assert "TimeoutError" in report.results[0].error
    assert report.failures == 1
    assert report.sure_lines == 1
    assert report.item_recall == pytest.approx(1 / 2)


def real_manifest(tmp_path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    return write_manifest(real_dir, {"id": "real-1"})


def test_real_providers_get_only_the_real_manifest(tmp_path):
    products = demo_products(load_demo_catalog())
    known = frozenset(p.name_uz for p in products)
    sets = load_sets(None, known, None, real_manifest(tmp_path))
    assert [s.id for s in sets.for_real_providers] == ["real-1"]
    assert len(sets.every) == len(load_manifest(MANIFEST_PATH, known)) + 1
    assert sets.for_provider(ReferenceSpeechToText(FakeAudioConverter())) == sets.every
    assert sets.for_provider(FakeSpeechToText(name="aisha")) == sets.for_real_providers


def test_without_a_real_manifest_every_provider_gets_the_placeholders(tmp_path):
    known = frozenset(p.name_uz for p in demo_products(load_demo_catalog()))
    sets = load_sets(None, known, 2, tmp_path / "absent.json")
    assert sets.every == sets.for_real_providers
    assert len(sets.every) == 2


@pytest.mark.parametrize("limit", ["0", "-3", "x"])
def test_limit_must_be_positive(limit, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--limit", limit], environ={})
    assert stopped.value.code == 2


def test_sure_column_is_printed(capsys):
    assert main(["--manifest", str(MANIFEST_PATH)], environ={}) == 0
    header = capsys.readouterr().out.splitlines()[1]
    assert "sure" in header.split()


def test_placeholders_are_written_only_under_the_placeholder_folder(tmp_path):
    assert placeholder_target("samples/placeholder/uz-01.ogg") is not None
    assert placeholder_target("samples/real/uz-ab-01.ogg") is None
    assert placeholder_target("../../app/main.py") is None


def test_placeholder_generator_exits_2_on_unexpected_error(tmp_path, capsys):
    bad = tmp_path / "m.json"
    bad.write_text("[{}]", encoding="utf-8")
    assert make_placeholders_main(bad) == 2
    assert len(capsys.readouterr().err.strip().splitlines()) == 1
