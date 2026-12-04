import pytest

from app.core.delivery.yandex_api import PICKED_UP, map_status
from app.core.settings.errors import InvalidType
from app.core.settings.registry import REGISTRY
from app.core.settings.service import coerce_text

URL = REGISTRY["delivery.yandex_api_url"]
EMAIL = REGISTRY["delivery.yandex_pickup_email"]


@pytest.mark.parametrize(
    "value", ["https://b2b.taxi.yandex.net", "https://b2b.taxi.tst.yandex.net/"]
)
def test_yandex_api_url_accepts_only_the_yandex_hosts(value):
    assert coerce_text(URL, value) == value


@pytest.mark.parametrize(
    "value",
    [
        "http://b2b.taxi.yandex.net",
        "https://evil.example",
        "https://b2b.taxi.yandex.net.evil.example",
        "https://b2b.taxi.yandex.net@evil.example",
        "https://b2b.taxi.yandex.net/path",
        "",
    ],
)
def test_yandex_api_url_refuses_any_other_host_or_scheme(value):
    with pytest.raises(InvalidType):
        coerce_text(URL, value)


def test_yandex_pickup_email_is_optional_and_validated():
    assert coerce_text(EMAIL, "") == ""
    assert coerce_text(EMAIL, "shop@example.uz") == "shop@example.uz"
    with pytest.raises(InvalidType):
        coerce_text(EMAIL, "not-an-email")


def test_pay_waiting_is_in_the_picked_up_group():
    assert map_status("pay_waiting", False) == PICKED_UP
    assert map_status("pay_waiting", True) == PICKED_UP
