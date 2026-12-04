from app.core.payments.click import (
    COMPLETE,
    PREPARE,
    ClickCode,
    click_sign,
    parse_request,
    response,
    whole_amount,
)
from app.infra.click.fake import ClickSimulator


def test_sign_matches_the_documented_md5_formula_for_prepare_and_complete():
    when = "2026-12-04 10:00:00"
    assert click_sign("1", "2", "key", "order", "", "1000", "0", when) == (
        "2b05b3ff0d9cb5f26e010e450e50a863"
    )
    assert click_sign("1", "2", "key", "order", "7", "1000", "1", when) == (
        "97befcd532653d704693640e48074a1a"
    )


def test_amount_accepts_whole_soum_with_optional_zero_fraction_only():
    cases = [
        ("15000", 15000),
        ("15000.00", 15000),
        ("15000.0", 15000),
        ("15000.50", None),
        ("-1", None),
        ("0", None),
        ("1e3", None),
        ("NaN", None),
        ("", None),
    ]
    for raw, expected in cases:
        assert whole_amount(raw) == expected, raw


def test_complete_without_prepare_id_or_with_non_numeric_ids_is_a_bad_request():
    sim = ClickSimulator("1", "k")
    form = sim.complete(5, "o", "100", 3)
    del form["merchant_prepare_id"]
    assert parse_request(form, COMPLETE) is None
    assert parse_request({**sim.prepare(5, "o", "100"), "click_trans_id": "x"}, PREPARE) is None
    assert parse_request({**sim.prepare(5, "o", "100"), "sign_time": "a" * 65}, PREPARE) is None
    assert parse_request(sim.prepare(5, "o", "100"), PREPARE) is not None


def test_responses_use_the_documented_field_names():
    prepare = response(
        {"click_trans_id": "5", "merchant_trans_id": "o"}, PREPARE, ClickCode.SUCCESS, 9
    )
    assert prepare == {
        "click_trans_id": 5,
        "merchant_trans_id": "o",
        "merchant_prepare_id": 9,
        "error": 0,
        "error_note": "Success",
    }
    complete = response({}, COMPLETE, ClickCode.SIGN_FAILED)
    assert set(complete) == {
        "click_trans_id",
        "merchant_trans_id",
        "merchant_confirm_id",
        "error",
        "error_note",
    }
    assert complete["error"] == -1
