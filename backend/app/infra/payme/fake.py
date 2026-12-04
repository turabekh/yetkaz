import base64
from dataclasses import dataclass, field
from itertools import count
from typing import Any


@dataclass
class PaymeSimulator:
    login: str
    key: str
    time: int = 1_796_378_400_000
    ids: count = field(default_factory=lambda: count(1))
    calls: count = field(default_factory=lambda: count(1))

    def next_payme_id(self) -> str:
        return f"{next(self.ids):024x}"

    def authorization(self, key: str | None = None) -> str:
        raw = f"{self.login}:{key if key is not None else self.key}".encode()
        return f"Basic {base64.b64encode(raw).decode()}"

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": next(self.calls), "method": method, "params": params}

    def check_perform(self, order_id: str, amount: int) -> dict[str, Any]:
        return self.rpc(
            "CheckPerformTransaction", {"amount": amount, "account": {"order_id": order_id}}
        )

    def create(
        self, payme_id: str, order_id: str, amount: int, time: int | None = None
    ) -> dict[str, Any]:
        return self.rpc(
            "CreateTransaction",
            {
                "id": payme_id,
                "time": time if time is not None else self.time,
                "amount": amount,
                "account": {"order_id": order_id},
            },
        )

    def perform(self, payme_id: str) -> dict[str, Any]:
        return self.rpc("PerformTransaction", {"id": payme_id})

    def cancel(self, payme_id: str, reason: int) -> dict[str, Any]:
        return self.rpc("CancelTransaction", {"id": payme_id, "reason": reason})

    def check(self, payme_id: str) -> dict[str, Any]:
        return self.rpc("CheckTransaction", {"id": payme_id})

    def statement(self, start: int, end: int) -> dict[str, Any]:
        return self.rpc("GetStatement", {"from": start, "to": end})
