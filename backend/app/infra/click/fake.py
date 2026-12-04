from dataclasses import dataclass, field
from itertools import count

from app.core.payments.click import COMPLETE, PREPARE, click_sign


@dataclass
class ClickSimulator:
    service_id: str
    secret_key: str
    sign_time: str = "2026-12-04 10:00:00"
    ids: count = field(default_factory=lambda: count(9_000_000_001))

    def next_click_id(self) -> int:
        return next(self.ids)

    def signed(
        self,
        click_trans_id: int,
        order_id: str,
        amount: str,
        action: int,
        merchant_prepare_id: int | None = None,
        error: int = 0,
        secret_key: str | None = None,
    ) -> dict[str, str]:
        prepare = str(merchant_prepare_id) if merchant_prepare_id is not None else ""
        form = {
            "click_trans_id": str(click_trans_id),
            "service_id": self.service_id,
            "click_paydoc_id": str(click_trans_id + 1),
            "merchant_trans_id": order_id,
            "amount": amount,
            "action": str(action),
            "error": str(error),
            "error_note": "Success" if error == 0 else "Failed",
            "sign_time": self.sign_time,
            "sign_string": click_sign(
                str(click_trans_id),
                self.service_id,
                secret_key if secret_key is not None else self.secret_key,
                order_id,
                prepare if action == COMPLETE else "",
                amount,
                str(action),
                self.sign_time,
            ),
        }
        if action == COMPLETE:
            form["merchant_prepare_id"] = prepare
        return form

    def prepare(
        self, click_trans_id: int, order_id: str, amount: str, secret_key: str | None = None
    ) -> dict[str, str]:
        return self.signed(click_trans_id, order_id, amount, PREPARE, secret_key=secret_key)

    def complete(
        self,
        click_trans_id: int,
        order_id: str,
        amount: str,
        merchant_prepare_id: int,
        error: int = 0,
        secret_key: str | None = None,
    ) -> dict[str, str]:
        return self.signed(
            click_trans_id, order_id, amount, COMPLETE, merchant_prepare_id, error, secret_key
        )
