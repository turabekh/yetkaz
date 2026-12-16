import hashlib
import hmac
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.flags.service import FlagsService
from app.core.inventory.ports import SettingsReader
from app.core.orders.payment_due import amount_due
from app.core.orders.placement import OrderStatus
from app.core.orders.status import OrderAdminRepo
from app.core.payments.click_config import SERVICE_ID, click_config
from app.core.payments.entities import PaymentMethod
from app.core.payments.service import PaymentService

PREPARE = 0
COMPLETE = 1
ID_MAX = 2**63 - 1
FIELD_MAX = 64
CLICK_CALLBACKS_DEFAULT = 120
AMOUNT_PATTERN = re.compile(r"^(\d{1,16})(?:\.0{1,2})?$")
INT_PATTERN = re.compile(r"^-?\d{1,19}$")


class ClickCode(IntEnum):
    SUCCESS = 0
    SIGN_FAILED = -1
    BAD_AMOUNT = -2
    ACTION_NOT_FOUND = -3
    ALREADY_PAID = -4
    ORDER_NOT_FOUND = -5
    TRANSACTION_NOT_FOUND = -6
    UPDATE_FAILED = -7
    BAD_REQUEST = -8
    CANCELLED = -9


NOTES = {
    ClickCode.SUCCESS: "Success",
    ClickCode.SIGN_FAILED: "SIGN CHECK FAILED!",
    ClickCode.BAD_AMOUNT: "Incorrect parameter amount",
    ClickCode.ACTION_NOT_FOUND: "Action not found",
    ClickCode.ALREADY_PAID: "Already paid",
    ClickCode.ORDER_NOT_FOUND: "User does not exist",
    ClickCode.TRANSACTION_NOT_FOUND: "Transaction does not exist",
    ClickCode.UPDATE_FAILED: "Failed to update user",
    ClickCode.BAD_REQUEST: "Error in request from click",
    ClickCode.CANCELLED: "Transaction cancelled",
}


class ClickState:
    PREPARED = "prepared"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class ClickTransaction:
    id: int | None
    store_id: str
    order_id: str
    click_trans_id: int
    click_paydoc_id: int | None
    amount: int
    status: str
    payment_id: str | None = None
    completed_at: datetime | None = None


class ClickRepo(Protocol):
    async def resolve_store(
        self, order_id: str | None, click_trans_id: int | None
    ) -> str | None: ...

    async def store_ids(self) -> list[str]: ...

    async def lock_click(self, click_trans_id: int) -> None: ...

    async def by_click_id(self, store_id: str, click_trans_id: int) -> ClickTransaction | None: ...

    async def get(self, store_id: str, transaction_id: int) -> ClickTransaction | None: ...

    async def add(self, transaction: ClickTransaction) -> int: ...

    async def save(self, transaction: ClickTransaction) -> None: ...


def click_sign(
    click_trans_id: str,
    service_id: str,
    secret_key: str,
    merchant_trans_id: str,
    merchant_prepare_id: str,
    amount: str,
    action: str,
    sign_time: str,
) -> str:
    text = (
        f"{click_trans_id}{service_id}{secret_key}{merchant_trans_id}"
        f"{merchant_prepare_id}{amount}{action}{sign_time}"
    )
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def whole_amount(raw: str) -> int | None:
    match = AMOUNT_PATTERN.match(raw)
    if match is None:
        return None
    value = int(match.group(1))
    return value if value > 0 else None


def small_int(raw: str | None) -> int | None:
    if raw is None or not INT_PATTERN.match(raw):
        return None
    value = int(raw)
    return value if -ID_MAX <= value <= ID_MAX else None


def order_uuid(raw: str) -> str | None:
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


@dataclass(frozen=True)
class ClickRequest:
    click_trans_id: int
    service_id: str
    click_paydoc_id: int | None
    merchant_trans_id: str
    merchant_prepare_id: int | None
    amount: str
    action: int
    error: int
    sign_time: str
    sign_string: str
    raw: Mapping[str, str]


REQUIRED = (
    "click_trans_id",
    "service_id",
    "merchant_trans_id",
    "amount",
    "action",
    "sign_time",
    "sign_string",
)


def is_md5_hex(value: str) -> bool:
    return len(value) == 32 and all(c in "0123456789abcdef" for c in value)


def parse_request(form: Mapping[str, Any], endpoint: int) -> ClickRequest | None:
    raw = {k: str(v).strip() for k, v in form.items() if isinstance(v, str)}
    needed = REQUIRED + (("merchant_prepare_id",) if endpoint == COMPLETE else ())
    if any(not raw.get(k) or len(raw[k]) > FIELD_MAX for k in needed):
        return None
    click_trans_id = small_int(raw["click_trans_id"])
    action = small_int(raw["action"])
    error = small_int(raw.get("error") or "0")
    paydoc = small_int(raw.get("click_paydoc_id")) if raw.get("click_paydoc_id") else None
    prepare_id = small_int(raw["merchant_prepare_id"]) if raw.get("merchant_prepare_id") else None
    if click_trans_id is None or click_trans_id <= 0 or action is None or error is None:
        return None
    if endpoint == COMPLETE and prepare_id is None:
        return None
    return ClickRequest(
        click_trans_id,
        raw["service_id"],
        paydoc,
        raw["merchant_trans_id"],
        prepare_id,
        raw["amount"],
        action,
        error,
        raw["sign_time"],
        raw["sign_string"].lower(),
        raw,
    )


def response(
    form: Mapping[str, Any], endpoint: int, code: ClickCode, transaction_id: int | None = None
) -> dict[str, Any]:
    click_trans_id = small_int(str(form.get("click_trans_id", "")))
    body: dict[str, Any] = {
        "click_trans_id": click_trans_id,
        "merchant_trans_id": str(form.get("merchant_trans_id") or "")[:FIELD_MAX] or None,
    }
    key = "merchant_prepare_id" if endpoint == PREPARE else "merchant_confirm_id"
    body[key] = transaction_id
    body["error"] = int(code)
    body["error_note"] = NOTES[code]
    return body


@dataclass
class ClickCallbacks:
    repo: ClickRepo
    orders: OrderAdminRepo
    payments: PaymentService
    settings: SettingsReader
    flags: FlagsService
    clock: Clock

    async def shop_of(
        self, order_id: str | None, click_trans_id: int | None, service_id: str | None
    ) -> str | None:
        store_id = await self.repo.resolve_store(order_id, click_trans_id)
        if store_id is not None or not service_id:
            return store_id
        for candidate in await self.repo.store_ids():
            known = await self.settings.get(SERVICE_ID, candidate)
            if isinstance(known, str) and known.strip() == service_id:
                return candidate
        return None

    async def callbacks_per_minute(self, form: Mapping[str, Any]) -> int:
        raw = form.get("merchant_trans_id")
        order_id = order_uuid(raw[:FIELD_MAX]) if isinstance(raw, str) else None
        trans = form.get("click_trans_id")
        service = form.get("service_id")
        store_id = await self.shop_of(
            order_id,
            small_int(trans.strip()) if isinstance(trans, str) else None,
            service.strip()[:FIELD_MAX] if isinstance(service, str) else None,
        )
        if store_id is None:
            return CLICK_CALLBACKS_DEFAULT
        return int(await self.settings.get("payments.click_callbacks_per_minute", store_id))

    async def prepare(self, form: Mapping[str, Any]) -> dict[str, Any]:
        return await self.handle(form, PREPARE)

    async def complete(self, form: Mapping[str, Any]) -> dict[str, Any]:
        return await self.handle(form, COMPLETE)

    async def handle(self, form: Mapping[str, Any], endpoint: int) -> dict[str, Any]:
        request = parse_request(form, endpoint)
        if request is None:
            return response(form, endpoint, ClickCode.BAD_REQUEST)
        order_id = order_uuid(request.merchant_trans_id)
        store_id = await self.shop_of(order_id, request.click_trans_id, request.service_id)
        if store_id is None:
            return response(form, endpoint, ClickCode.ORDER_NOT_FOUND)
        if not await self.flags.is_on("pay.click", store_id):
            return response(form, endpoint, ClickCode.BAD_REQUEST)
        config = await click_config(self.settings, store_id)
        if config is None or request.service_id != config.service_id:
            return response(form, endpoint, ClickCode.BAD_REQUEST)
        expected = click_sign(
            request.raw["click_trans_id"],
            request.raw["service_id"],
            config.secret_key,
            request.raw["merchant_trans_id"],
            request.raw.get("merchant_prepare_id", "") if request.action == COMPLETE else "",
            request.raw["amount"],
            request.raw["action"],
            request.sign_time,
        )
        if not is_md5_hex(request.sign_string) or not hmac.compare_digest(
            expected.encode(), request.sign_string.encode()
        ):
            return response(form, endpoint, ClickCode.SIGN_FAILED)
        if request.action != endpoint:
            return response(form, endpoint, ClickCode.ACTION_NOT_FOUND)
        amount = whole_amount(request.amount)
        if amount is None:
            return response(form, endpoint, ClickCode.BAD_AMOUNT)
        if order_id is None:
            return response(form, endpoint, ClickCode.ORDER_NOT_FOUND)
        await self.repo.lock_click(request.click_trans_id)
        if endpoint == PREPARE:
            return await self.do_prepare(form, request, store_id, order_id, amount)
        return await self.do_complete(form, request, store_id, order_id, amount)

    async def do_prepare(
        self,
        form: Mapping[str, Any],
        request: ClickRequest,
        store_id: str,
        order_id: str,
        amount: int,
    ) -> dict[str, Any]:
        existing = await self.repo.by_click_id(store_id, request.click_trans_id)
        if existing is not None:
            if existing.order_id != order_id or existing.amount != amount:
                return response(form, PREPARE, ClickCode.TRANSACTION_NOT_FOUND)
            code = {
                ClickState.PREPARED: ClickCode.SUCCESS,
                ClickState.COMPLETED: ClickCode.ALREADY_PAID,
            }.get(existing.status, ClickCode.CANCELLED)
            return response(form, PREPARE, code, existing.id)
        order = await self.orders.lock(store_id, order_id)
        if order is None or order.payment_method != PaymentMethod.CLICK.value:
            return response(form, PREPARE, ClickCode.ORDER_NOT_FOUND)
        if order.status == OrderStatus.CANCELLED.value:
            return response(form, PREPARE, ClickCode.CANCELLED)
        due = amount_due(order.total, order.amount_paid)
        if due == 0:
            return response(form, PREPARE, ClickCode.ALREADY_PAID)
        if amount != due:
            return response(form, PREPARE, ClickCode.BAD_AMOUNT)
        transaction = ClickTransaction(
            None,
            store_id,
            order_id,
            request.click_trans_id,
            request.click_paydoc_id,
            amount,
            ClickState.PREPARED,
        )
        transaction.id = await self.repo.add(transaction)
        await self.payments.audit.record(
            "payment.click_prepared",
            "order",
            order_id,
            None,
            {"click_trans_id": request.click_trans_id, "amount": amount, "via": "click"},
            store_id=store_id,
            actor_id=None,
        )
        return response(form, PREPARE, ClickCode.SUCCESS, transaction.id)

    async def do_complete(
        self,
        form: Mapping[str, Any],
        request: ClickRequest,
        store_id: str,
        order_id: str,
        amount: int,
    ) -> dict[str, Any]:
        prepare_id = request.merchant_prepare_id
        found = await self.repo.get(store_id, prepare_id) if prepare_id is not None else None
        if (
            found is None
            or found.click_trans_id != request.click_trans_id
            or found.order_id != order_id
        ):
            return response(form, COMPLETE, ClickCode.TRANSACTION_NOT_FOUND)
        order = await self.orders.lock(store_id, order_id)
        transaction = await self.repo.get(store_id, found.id or 0)
        if transaction is None or order is None:
            return response(form, COMPLETE, ClickCode.ORDER_NOT_FOUND)
        if transaction.status == ClickState.COMPLETED:
            code = ClickCode.SUCCESS if request.error >= 0 else ClickCode.ALREADY_PAID
            return response(form, COMPLETE, code, transaction.id)
        if transaction.status == ClickState.CANCELLED:
            return response(form, COMPLETE, ClickCode.CANCELLED, transaction.id)
        if request.error < 0 or order.status == OrderStatus.CANCELLED.value:
            await self.cancel(transaction, request.error)
            return response(form, COMPLETE, ClickCode.CANCELLED, transaction.id)
        if amount != transaction.amount:
            return response(form, COMPLETE, ClickCode.BAD_AMOUNT)
        due = amount_due(order.total, order.amount_paid)
        if due == 0:
            return response(form, COMPLETE, ClickCode.ALREADY_PAID)
        if amount != due:
            return response(form, COMPLETE, ClickCode.BAD_AMOUNT)
        payment = await self.payments.record_click(order, amount, request.click_trans_id)
        transaction.status = ClickState.COMPLETED
        transaction.payment_id = payment.id
        transaction.completed_at = self.clock.now()
        await self.repo.save(transaction)
        return response(form, COMPLETE, ClickCode.SUCCESS, transaction.id)

    async def cancel(self, transaction: ClickTransaction, error: int) -> None:
        transaction.status = ClickState.CANCELLED
        await self.repo.save(transaction)
        await self.payments.audit.record(
            "payment.click_cancelled",
            "order",
            transaction.order_id,
            {"status": ClickState.PREPARED},
            {
                "status": ClickState.CANCELLED,
                "click_trans_id": transaction.click_trans_id,
                "error": error,
                "via": "click",
            },
            store_id=transaction.store_id,
            actor_id=None,
        )
