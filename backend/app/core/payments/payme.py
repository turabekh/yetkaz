import base64
import hmac
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.flags.service import FlagsService
from app.core.inventory.ports import SettingsReader
from app.core.orders.payment_due import amount_due
from app.core.orders.placement import Order, OrderStatus
from app.core.orders.status import OrderAdminRepo
from app.core.payments.entities import PaymentMethod
from app.core.payments.service import PaymentService

PAYME_CALLBACKS_DEFAULT = 120
TIMEOUT_MS = 43_200_000
TIYIN = 100
INT_MAX = 2**53 - 1
PAYME_ID_MAX = 24
LOGIN_KEY = "payments.payme_login"
SECRET_KEY = "payments.payme_secret_key"
MERCHANT_KEY = "payments.payme_merchant_id"
ACCOUNT_FIELD = "order_id"
STATEMENT_CAP = 10_000
log = logging.getLogger(__name__)


class PaymeCode(IntEnum):
    NOT_POST = -32300
    PARSE_ERROR = -32700
    BAD_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    NO_PRIVILEGES = -32504
    SYSTEM_ERROR = -32400
    BAD_AMOUNT = -31001
    NOT_FOUND = -31003
    CANNOT_CANCEL = -31007
    NOT_POSSIBLE = -31008
    BAD_ACCOUNT = -31050


MESSAGES = {
    PaymeCode.NOT_POST: (
        "Метод запроса не POST",
        "So\u2018rov usuli POST emas",
        "Not a POST request",
    ),
    PaymeCode.PARSE_ERROR: ("Ошибка разбора JSON", "JSON xatosi", "Parse error"),
    PaymeCode.BAD_REQUEST: (
        "Неверный запрос",
        "Noto\u2018g\u2018ri so\u2018rov",
        "Invalid request",
    ),
    PaymeCode.METHOD_NOT_FOUND: ("Метод не найден", "Usul topilmadi", "Method not found"),
    PaymeCode.NO_PRIVILEGES: (
        "Недостаточно привилегий",
        "Huquqlar yetarli emas",
        "Insufficient privileges",
    ),
    PaymeCode.SYSTEM_ERROR: ("Системная ошибка", "Tizim xatosi", "System error"),
    PaymeCode.BAD_AMOUNT: ("Неверная сумма", "Noto\u2018g\u2018ri summa", "Incorrect amount"),
    PaymeCode.NOT_FOUND: (
        "Транзакция не найдена",
        "Tranzaksiya topilmadi",
        "Transaction not found",
    ),
    PaymeCode.CANNOT_CANCEL: (
        "Заказ выполнен, отмена невозможна",
        "Buyurtma bajarilgan, bekor qilib bo\u2018lmaydi",
        "Order fulfilled, cannot cancel",
    ),
    PaymeCode.NOT_POSSIBLE: (
        "Невозможно выполнить операцию",
        "Amalni bajarib bo\u2018lmaydi",
        "Operation not possible",
    ),
    PaymeCode.BAD_ACCOUNT: ("Заказ не найден", "Buyurtma topilmadi", "Order not found"),
}


class PaymeState(IntEnum):
    CREATED = 1
    PERFORMED = 2
    CANCELLED = -1
    CANCELLED_AFTER_PERFORM = -2


class PaymeReason(IntEnum):
    TIMEOUT = 4


@dataclass
class PaymeTransaction:
    id: int | None
    store_id: str
    order_id: str
    payme_id: str
    time: int
    amount: int
    state: int
    reason: int | None
    create_time: int
    perform_time: int = 0
    cancel_time: int = 0
    payment_id: str | None = None
    refund_id: str | None = None


class PaymeRepo(Protocol):
    async def resolve_store(
        self, order_id: str | None, payme_id: str | None = None
    ) -> str | None: ...

    async def store_ids(self) -> list[str]: ...

    async def lock_key(self, key: str) -> None: ...

    async def by_payme_id(self, store_id: str, payme_id: str) -> PaymeTransaction | None: ...

    async def active_for_order(self, store_id: str, order_id: str) -> PaymeTransaction | None: ...

    async def add(self, transaction: PaymeTransaction) -> int: ...

    async def save(self, transaction: PaymeTransaction) -> None: ...

    async def statement(self, store_id: str, start: int, end: int) -> list[PaymeTransaction]: ...


class PaymeError(Exception):
    def __init__(self, code: PaymeCode, data: str | None = None) -> None:
        super().__init__(int(code))
        self.code = code
        self.data = data


def error_body(request_id: Any, code: PaymeCode, data: str | None = None) -> dict[str, Any]:
    ru, uz, en = MESSAGES[code]
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": int(code), "message": {"ru": ru, "uz": uz, "en": en}, "data": data},
    }


def result_body(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def safe_id(raw: Any) -> Any:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int) and abs(raw) <= INT_MAX:
        return raw
    if isinstance(raw, str) and len(raw) <= 64:
        return raw
    return None


def basic_credentials(header: str | None) -> tuple[str, str] | None:
    if not header or not header.startswith("Basic ") or len(header) > 1024:
        return None
    if not header.isascii():
        return None
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode()
    except ValueError:
        return None
    login, sep, password = decoded.partition(":")
    return (login, password) if sep else None


def positive_int(raw: Any, name: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0 or raw > INT_MAX:
        raise PaymeError(PaymeCode.BAD_REQUEST, name)
    return raw


def payme_id(params: Mapping[str, Any]) -> str:
    raw = params.get("id")
    if not isinstance(raw, str) or not 0 < len(raw) <= PAYME_ID_MAX:
        raise PaymeError(PaymeCode.BAD_REQUEST, "id")
    return raw


def account_order(params: Mapping[str, Any]) -> str:
    account = params.get("account")
    if not isinstance(account, dict):
        raise PaymeError(PaymeCode.BAD_REQUEST, "account")
    raw = account.get(ACCOUNT_FIELD)
    if not isinstance(raw, str) or len(raw) > 64:
        raise PaymeError(PaymeCode.BAD_ACCOUNT, ACCOUNT_FIELD)
    try:
        return str(uuid.UUID(raw))
    except ValueError as exc:
        raise PaymeError(PaymeCode.BAD_ACCOUNT, ACCOUNT_FIELD) from exc


def store_hint(params: Any) -> tuple[str | None, str | None]:
    if not isinstance(params, dict):
        return None, None
    account = params.get("account")
    raw = account.get(ACCOUNT_FIELD) if isinstance(account, dict) else None
    order_id = None
    if isinstance(raw, str) and len(raw) <= 64:
        try:
            order_id = str(uuid.UUID(raw))
        except ValueError:
            order_id = None
    external = params.get("id")
    external_id = external if isinstance(external, str) and len(external) <= 24 else None
    return order_id, external_id


def transaction_result(transaction: PaymeTransaction) -> dict[str, Any]:
    return {
        "create_time": transaction.create_time,
        "perform_time": transaction.perform_time,
        "cancel_time": transaction.cancel_time,
        "transaction": str(transaction.id),
        "state": transaction.state,
        "reason": transaction.reason,
    }


def statement_item(transaction: PaymeTransaction) -> dict[str, Any]:
    return {
        "id": transaction.payme_id,
        "time": transaction.time,
        "amount": transaction.amount,
        "account": {ACCOUNT_FIELD: transaction.order_id},
        **transaction_result(transaction),
        "receivers": None,
    }


@dataclass
class PaymeCallbacks:
    repo: PaymeRepo
    orders: OrderAdminRepo
    payments: PaymentService
    settings: SettingsReader
    flags: FlagsService
    clock: Clock

    def now_ms(self) -> int:
        return int(self.clock.now().timestamp() * 1000)

    async def callbacks_per_minute(self, store_id: str | None = None) -> int:
        if store_id is None:
            return PAYME_CALLBACKS_DEFAULT
        return int(await self.settings.get("payments.payme_callbacks_per_minute", store_id))

    async def owns(self, store_id: str, credentials: tuple[str, str]) -> bool:
        login = await self.settings.get(LOGIN_KEY, store_id)
        secret = await self.settings.get(SECRET_KEY, store_id)
        if not isinstance(login, str) or not isinstance(secret, str):
            return False
        if not login.strip() or not secret.strip():
            return False
        given = f"{credentials[0]}:{credentials[1]}".encode()
        expected = f"{login.strip()}:{secret.strip()}".encode()
        return hmac.compare_digest(given, expected)

    async def shop_of(self, authorization: str | None, params: Any) -> str | None:
        credentials = basic_credentials(authorization)
        if credentials is None:
            return None
        store_id = await self.repo.resolve_store(*store_hint(params))
        if store_id is not None:
            return store_id
        for candidate in await self.repo.store_ids():
            if await self.owns(candidate, credentials):
                return candidate
        return None

    async def authorised_store(self, authorization: str | None, params: Any) -> str | None:
        credentials = basic_credentials(authorization)
        if credentials is None:
            return None
        store_id = await self.shop_of(authorization, params)
        if store_id is None or not await self.flags.is_on("pay.payme", store_id):
            return None
        return store_id if await self.owns(store_id, credentials) else None

    async def handle(self, body: Any, authorization: str | None) -> dict[str, Any]:
        if not isinstance(body, dict):
            return error_body(None, PaymeCode.BAD_REQUEST)
        request_id = safe_id(body.get("id"))
        store_id = await self.authorised_store(authorization, body.get("params"))
        if store_id is None:
            return error_body(request_id, PaymeCode.NO_PRIVILEGES)
        method = body.get("method")
        params = body.get("params")
        if not isinstance(method, str) or not isinstance(params, dict):
            return error_body(request_id, PaymeCode.BAD_REQUEST)
        handler = {
            "CheckPerformTransaction": self.check_perform,
            "CreateTransaction": self.create,
            "PerformTransaction": self.perform,
            "CancelTransaction": self.cancel,
            "CheckTransaction": self.check,
            "GetStatement": self.statement,
        }.get(method)
        if handler is None:
            return error_body(request_id, PaymeCode.METHOD_NOT_FOUND, method[:64])
        try:
            return result_body(request_id, await handler(store_id, params))
        except PaymeError as error:
            return error_body(request_id, error.code, error.data)

    async def payable_order(self, store_id: str, order_id: str, amount: int) -> Order:
        order = await self.orders.lock(store_id, order_id)
        if (
            order is None
            or order.payment_method != PaymentMethod.PAYME.value
            or order.status == OrderStatus.CANCELLED.value
        ):
            raise PaymeError(PaymeCode.BAD_ACCOUNT, ACCOUNT_FIELD)
        due = amount_due(order.total, order.amount_paid, order.status)
        if due == 0:
            raise PaymeError(PaymeCode.NOT_POSSIBLE)
        if amount != due * TIYIN:
            raise PaymeError(PaymeCode.BAD_AMOUNT, "amount")
        return order

    async def check_perform(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        amount = positive_int(params.get("amount"), "amount")
        order_id = account_order(params)
        await self.payable_order(store_id, order_id, amount)
        return {"allow": True}

    async def timed_out(self, transaction: PaymeTransaction) -> bool:
        if transaction.state != PaymeState.CREATED:
            return False
        if self.now_ms() - transaction.create_time <= TIMEOUT_MS:
            return False
        transaction.state = PaymeState.CANCELLED
        transaction.reason = PaymeReason.TIMEOUT
        transaction.cancel_time = self.now_ms()
        await self.repo.save(transaction)
        await self.audit_change("payment.payme_timed_out", transaction)
        return True

    async def create(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        external_id = payme_id(params)
        time = positive_int(params.get("time"), "time")
        amount = positive_int(params.get("amount"), "amount")
        order_id = account_order(params)
        seen = await self.repo.active_for_order(store_id, order_id)
        locked_ids = sorted({external_id} | ({seen.payme_id} if seen else set()))
        for locked_id in locked_ids:
            await self.repo.lock_key(f"payme:{locked_id}")
        existing = await self.repo.by_payme_id(store_id, external_id)
        if existing is not None:
            if existing.order_id != order_id or existing.amount != amount:
                raise PaymeError(PaymeCode.NOT_POSSIBLE)
            if existing.state != PaymeState.CREATED or await self.timed_out(existing):
                raise PaymeError(PaymeCode.NOT_POSSIBLE)
            return self.created(existing)
        order = await self.payable_order(store_id, order_id, amount)
        active = await self.repo.active_for_order(store_id, order.id)
        if active is not None and active.payme_id not in locked_ids:
            raise PaymeError(PaymeCode.NOT_POSSIBLE)
        if active is not None and not await self.timed_out(active):
            raise PaymeError(PaymeCode.NOT_POSSIBLE)
        transaction = PaymeTransaction(
            None,
            store_id,
            order.id,
            external_id,
            time,
            amount,
            PaymeState.CREATED,
            None,
            self.now_ms(),
        )
        transaction.id = await self.repo.add(transaction)
        await self.audit_change("payment.payme_created", transaction)
        return self.created(transaction)

    def created(self, transaction: PaymeTransaction) -> dict[str, Any]:
        return {
            "create_time": transaction.create_time,
            "transaction": str(transaction.id),
            "state": transaction.state,
            "receivers": None,
        }

    async def locked(self, store_id: str, params: Mapping[str, Any]) -> PaymeTransaction:
        external_id = payme_id(params)
        await self.repo.lock_key(f"payme:{external_id}")
        transaction = await self.repo.by_payme_id(store_id, external_id)
        if transaction is None:
            raise PaymeError(PaymeCode.NOT_FOUND)
        return transaction

    async def perform(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        transaction = await self.locked(store_id, params)
        if transaction.state == PaymeState.CREATED and not await self.timed_out(transaction):
            order = await self.orders.lock(store_id, transaction.order_id)
            if (
                order is None
                or order.status == OrderStatus.CANCELLED.value
                or order.payment_method != PaymentMethod.PAYME.value
            ):
                raise PaymeError(PaymeCode.NOT_POSSIBLE)
            due = amount_due(order.total, order.amount_paid, order.status)
            if transaction.amount != due * TIYIN:
                raise PaymeError(PaymeCode.NOT_POSSIBLE)
            payment = await self.payments.record_payme(
                order, transaction.amount // TIYIN, transaction.payme_id
            )
            transaction.state = PaymeState.PERFORMED
            transaction.payment_id = payment.id
            transaction.perform_time = self.now_ms()
            await self.repo.save(transaction)
        if transaction.state != PaymeState.PERFORMED:
            raise PaymeError(PaymeCode.NOT_POSSIBLE)
        return {
            "transaction": str(transaction.id),
            "perform_time": transaction.perform_time,
            "state": transaction.state,
        }

    async def cancel(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        reason = params.get("reason")
        if isinstance(reason, bool) or not isinstance(reason, int) or not 0 < reason < 100:
            raise PaymeError(PaymeCode.BAD_REQUEST, "reason")
        transaction = await self.locked(store_id, params)
        if transaction.state == PaymeState.CREATED:
            transaction.state = PaymeState.CANCELLED
            transaction.reason = reason
            transaction.cancel_time = self.now_ms()
            await self.repo.save(transaction)
            await self.audit_change("payment.payme_cancelled", transaction)
        elif transaction.state == PaymeState.PERFORMED:
            order = await self.orders.lock(store_id, transaction.order_id)
            if order is None or order.status == OrderStatus.DELIVERED.value:
                raise PaymeError(PaymeCode.CANNOT_CANCEL)
            refundable = min(transaction.amount // TIYIN, max(0, order.amount_paid))
            if refundable > 0:
                refund = await self.payments.record_payme_refund(
                    order, refundable, transaction.payme_id
                )
                transaction.refund_id = refund.id
            transaction.state = PaymeState.CANCELLED_AFTER_PERFORM
            transaction.reason = reason
            transaction.cancel_time = self.now_ms()
            await self.repo.save(transaction)
            await self.audit_change("payment.payme_cancelled", transaction)
        return {
            "transaction": str(transaction.id),
            "cancel_time": transaction.cancel_time,
            "state": transaction.state,
        }

    async def check(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        external_id = payme_id(params)
        transaction = await self.repo.by_payme_id(store_id, external_id)
        if transaction is None:
            raise PaymeError(PaymeCode.NOT_FOUND)
        return transaction_result(transaction)

    async def statement(self, store_id: str, params: Mapping[str, Any]) -> dict[str, Any]:
        start = positive_int(params.get("from"), "from")
        end = positive_int(params.get("to"), "to")
        if end < start:
            raise PaymeError(PaymeCode.BAD_REQUEST, "to")
        rows = await self.repo.statement(store_id, start, end)
        if len(rows) >= STATEMENT_CAP:
            log.warning("payme statement capped at %s rows for %s..%s", STATEMENT_CAP, start, end)
        return {"transactions": [statement_item(row) for row in rows]}

    async def audit_change(self, action: str, transaction: PaymeTransaction) -> None:
        await self.payments.audit.record(
            action,
            "order",
            transaction.order_id,
            None,
            {
                "payme_id": transaction.payme_id,
                "amount": transaction.amount // TIYIN,
                "state": int(transaction.state),
                "reason": transaction.reason,
                "via": "payme",
            },
            store_id=transaction.store_id,
            actor_id=None,
        )
