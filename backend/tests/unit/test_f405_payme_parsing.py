import base64

import pytest

from app.core.payments.payme import PaymeError, basic_credentials, positive_int, safe_id
from app.core.payments.payme_config import PaymeConfig, payme_link


def basic(raw: str) -> str:
    return "Basic " + base64.b64encode(raw.encode()).decode()


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (basic("Paycom:key"), ("Paycom", "key")),
        (basic("Paycom:k:ey"), ("Paycom", "k:ey")),
        (basic("nocolon"), None),
        (None, None),
        ("", None),
        ("Bearer abc", None),
        ("Basic !!!", None),
        ("Basic " + base64.b64encode(b"\xff:\xfe").decode(), None),
        ("Basic " + "A" * 2000, None),
    ],
)
def test_basic_credentials_parses_only_well_formed_basic_headers(header, expected):
    assert basic_credentials(header) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (5, 5),
        ("abc", "abc"),
        (True, None),
        (2**53, None),
        ("x" * 65, None),
        (1.5, None),
        ({}, None),
    ],
)
def test_safe_id_echoes_only_bounded_ints_and_short_strings(raw, expected):
    assert safe_id(raw) == expected


@pytest.mark.parametrize("raw", [0, -1, True, 1.0, "5", None, 2**53])
def test_positive_int_refuses_non_positive_bool_float_and_oversized(raw):
    with pytest.raises(PaymeError) as caught:
        positive_int(raw, "amount")
    assert caught.value.code == -32600


def test_positive_int_accepts_the_largest_safe_integer():
    assert positive_int(2**53 - 1, "amount") == 2**53 - 1


def test_payme_link_encodes_merchant_order_tiyin_locale_and_return_url():
    config = PaymeConfig("Paycom", "k", "m1", "https://test.paycom.uz")
    url = payme_link(config, "o-1", 1500, "ru", "https://shop.example.uz/orders/o-1")
    host, encoded = url.rsplit("/", 1)
    assert host == "https://test.paycom.uz"
    assert base64.b64decode(encoded).decode() == (
        "m=m1;ac.order_id=o-1;a=150000;l=ru;c=https://shop.example.uz/orders/o-1"
    )
    other = payme_link(config, "o-1", 1, "en", None)
    assert base64.b64decode(other.rsplit("/", 1)[1]).decode() == "m=m1;ac.order_id=o-1;a=100;l=uz"


@pytest.mark.parametrize("header", ["Basic \xe9", "Basic QWxp\xe9", "Basic éQWxp"])
def test_basic_credentials_rejects_non_ascii_headers_without_raising(header):
    assert basic_credentials(header) is None
