import pytest

from app.core.delivery.errors import DeliveryTrackingInvalid
from app.core.delivery.yandex import allowed_hosts, tracking_dedupe, valid_fee, valid_tracking_url

HOSTS = allowed_hosts("yandex.uz,yandex.ru,yandex.com,go.yandex")


@pytest.mark.parametrize(
    "url",
    [
        "https://yandex.uz/route/abc",
        "https://dostavka.yandex.ru/track?id=1",
        "https://go.yandex/x/abc",
    ],
)
def test_https_links_on_allowed_yandex_hosts_are_accepted(url: str) -> None:
    assert valid_tracking_url(url, HOSTS) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://yandex.uz/route",
        "https://evil.com/yandex.uz",
        "https://yandex.uz.evil.com/x",
        "https://notyandex.ru/x",
        "https://user@yandex.uz/x",
        "https://yandex.uz:8443/x",
        "javascript:alert(1)",
        "https://yandex.uz/" + "a" * 500,
        "https://yandex.uz/a b",
        "",
    ],
)
def test_links_that_are_not_https_yandex_are_refused(url: str) -> None:
    with pytest.raises(DeliveryTrackingInvalid):
        valid_tracking_url(url, HOSTS)


def test_tracking_dedupe_changes_only_when_the_link_changes() -> None:
    assert tracking_dedupe("d", "https://yandex.uz/a") == tracking_dedupe(
        "d", "https://yandex.uz/a"
    )
    assert tracking_dedupe("d", "https://yandex.uz/a") != tracking_dedupe(
        "d", "https://yandex.uz/b"
    )


@pytest.mark.parametrize("fee", [-1, 2**53, True, 1.5, "100"])
def test_bad_fee_is_a_tracking_field_error(fee: object) -> None:
    with pytest.raises(DeliveryTrackingInvalid) as raised:
        valid_fee(fee)
    assert raised.value.fields == {"fee": "invalid"}


def test_fee_accepts_zero_and_integer_som() -> None:
    assert (valid_fee(None), valid_fee(0), valid_fee(45000)) == (None, 0, 45000)
