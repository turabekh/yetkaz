from collections.abc import AsyncIterator, Iterable
from typing import Annotated, Any

from fastapi import Depends, Request

from app.core.accounts.addresses import AddressService, MapsService
from app.core.accounts.entities import AccessClaims, Role
from app.core.accounts.errors import (
    ForbiddenRole,
    ImpersonationBlocked,
    ImpersonationEnded,
    NotSignedIn,
    SessionExpired,
)
from app.core.accounts.impersonation import ImpersonationService
from app.core.accounts.service import AuthService
from app.core.accounts.staff import StaffService
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.audit.entities import AuditContext
from app.core.audit.service import AuditService
from app.core.catalog.aliases import AliasAdmin
from app.core.catalog.categories import CategoryService
from app.core.catalog.customer_search import CustomerSearch
from app.core.catalog.photos import PhotoService
from app.core.catalog.product_import import ProductImportService
from app.core.catalog.products import ProductService
from app.core.catalog.storefront import StorefrontService
from app.core.delivery.couriers import DeliveryService
from app.core.delivery.quotes import CartDeliveryService
from app.core.delivery.yandex_jobs import YandexEstimator
from app.core.delivery.zones import DeliveryZoneService
from app.core.errors import DomainError
from app.core.flags.service import FlagsService
from app.core.fulfilment.picking import PickingService
from app.core.inventory.adjustments import StockAdjustmentService
from app.core.inventory.overview import StockOverviewService
from app.core.inventory.receiving import ReceivingService
from app.core.inventory.stocktake import StocktakeService
from app.core.orders.board import BoardService
from app.core.orders.buy_again import BuyAgainService
from app.core.orders.cart import CartService
from app.core.orders.chat import OrderChatService
from app.core.orders.new_orders import NewOrdersService
from app.core.orders.placement import OrderPlacementService
from app.core.orders.status import OrderStatusService
from app.core.payments.service import PaymentService
from app.core.reports.dashboard import DashboardService
from app.core.reports.service import ReportService
from app.core.sales.quick_sell import SaleService
from app.core.sales.returns import PosService
from app.core.sales.shifts import ShiftService
from app.core.settings.service import SettingsService
from app.core.tenancy.errors import UnknownHost
from app.core.tenancy.resolver import TenantResolver
from app.core.voice.operator import OperatorConsole

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
IMPERSONATION_COOKIE = "impersonation"
IMPERSONATION_STATE = "impersonation"
IMPERSONATION_CLEAR_STATE = "impersonation_clear"
REQUEST_STORE_STATE = "request_store_id"
IMPERSONATION_EXEMPT_PATHS = frozenset(
    {
        "/api/auth/login",
        "/api/auth/customer/login",
        "/api/auth/customer/register",
        "/api/auth/telegram-webapp",
        "/api/auth/logout",
        "/api/auth/refresh",
        "/api/admin/impersonate/stop",
        "/api/health",
        "/api/flags",
    }
)


def clear_impersonation(request: Request) -> None:
    request.scope.setdefault("state", {})[IMPERSONATION_CLEAR_STATE] = True


async def get_session(request: Request) -> AsyncIterator[Any]:
    async with request.app.state.unit_of_work() as session:
        yield session


# AI-CONTEXT: keep scope="function" so commit runs before the response, not after a 200.
DbSession = Annotated[Any, Depends(get_session, scope="function")]


async def resolve_request_store(request: Request, session: Any) -> str:
    state = request.scope.setdefault("state", {})
    cached = state.get(REQUEST_STORE_STATE)
    if cached is not None:
        return cached
    resolver: TenantResolver = request.app.state.tenant_resolver(session)
    store_id = await resolver.store_id(request.headers.get("host"))
    state[REQUEST_STORE_STATE] = store_id
    return store_id


async def request_store(request: Request, session: DbSession) -> str:
    return await resolve_request_store(request, session)


RequestStore = Annotated[str, Depends(request_store)]


async def optional_request_store(request: Request, session: DbSession) -> str | None:
    try:
        return await resolve_request_store(request, session)
    except UnknownHost:
        return None


OptionalRequestStore = Annotated[str | None, Depends(optional_request_store)]


def actor_claims(request: Request) -> AccessClaims | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        return None
    try:
        return request.app.state.access_tokens.decode(token, request.app.state.clock.now())
    except DomainError:
        return None


# AI-CONTEXT: a token minted for another shop's host is anonymous here; never trust it.
async def host_actor_claims(request: Request, session: Any) -> AccessClaims | None:
    actor = actor_claims(request)
    if actor is None:
        return None
    try:
        store_id = await resolve_request_store(request, session)
    except UnknownHost:
        return None
    return actor if actor.store_id == store_id else None


async def optional_claims(request: Request, session: DbSession) -> AccessClaims | None:
    actor = await host_actor_claims(request, session)
    if actor is None:
        return None
    if request.url.path in IMPERSONATION_EXEMPT_PATHS:
        return actor
    service: ImpersonationService = request.app.state.impersonation_service(session)
    try:
        claims = await service.resolve(actor, request.cookies.get(IMPERSONATION_COOKIE))
    except ImpersonationEnded:
        clear_impersonation(request)
        raise
    if claims.impersonator_id:
        request.scope.setdefault("state", {})[IMPERSONATION_STATE] = claims
    return claims


OptionalClaims = Annotated[AccessClaims | None, Depends(optional_claims)]


def get_audit_context(request: Request, claims: OptionalClaims) -> AuditContext:
    return AuditContext(
        store_id=claims.store_id if claims else None,
        actor_id=claims.user_id if claims else None,
        impersonator_id=claims.impersonator_id if claims else None,
        ip=request.client.host if request.client else None,
    )


AuditCtx = Annotated[AuditContext, Depends(get_audit_context)]


def get_auth_service(request: Request, session: DbSession, context: AuditCtx) -> AuthService:
    return request.app.state.auth_service(session, context)


Auth = Annotated[AuthService, Depends(get_auth_service)]


def get_telegram_link_service(
    request: Request, session: DbSession, context: AuditCtx
) -> TelegramLinkService:
    return request.app.state.telegram_link_service(session, context)


TelegramLink = Annotated[TelegramLinkService, Depends(get_telegram_link_service)]


def get_audit_service(request: Request, session: DbSession, context: AuditCtx) -> AuditService:
    return request.app.state.audit_service(session, context)


Audit = Annotated[AuditService, Depends(get_audit_service)]


async def get_actor_claims(request: Request, session: DbSession) -> AccessClaims:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise NotSignedIn()
    claims = request.app.state.access_tokens.decode(token, request.app.state.clock.now())
    if claims.store_id != await resolve_request_store(request, session):
        raise NotSignedIn()
    return claims


ActorClaims = Annotated[AccessClaims, Depends(get_actor_claims)]


def get_current_claims(request: Request, claims: OptionalClaims) -> AccessClaims:
    if claims is not None:
        return claims
    if not request.cookies.get(ACCESS_COOKIE):
        raise NotSignedIn()
    raise SessionExpired()


CurrentClaims = Annotated[AccessClaims, Depends(get_current_claims)]


# AI-CONTEXT: routes with /password or /payments in the path must use this; a test scans routes.
def refuse_while_impersonating(claims: CurrentClaims) -> AccessClaims:
    if claims.impersonator_id:
        raise ImpersonationBlocked()
    return claims


NotImpersonating = Depends(refuse_while_impersonating)


def get_impersonation_service(
    request: Request, session: DbSession, context: AuditCtx
) -> ImpersonationService:
    return request.app.state.impersonation_service(session, context)


Impersonation = Annotated[ImpersonationService, Depends(get_impersonation_service)]


def require_roles(*roles: Role | Iterable[Role]) -> Any:
    allowed: set[Role] = set()
    for role in roles:
        allowed.update([role] if isinstance(role, Role) else role)
    wanted = frozenset(allowed)

    def check(claims: CurrentClaims) -> AccessClaims:
        if not claims.has_any(wanted):
            raise ForbiddenRole()
        return claims

    return Depends(check)


def get_settings_service(
    request: Request, session: DbSession, context: AuditCtx
) -> SettingsService:
    return request.app.state.settings_service(session, context)


Settings = Annotated[SettingsService, Depends(get_settings_service)]


def get_flags_service(request: Request, session: DbSession, context: AuditCtx) -> FlagsService:
    return request.app.state.flags_service(session, context)


Flags = Annotated[FlagsService, Depends(get_flags_service)]


def get_staff_service(request: Request, session: DbSession, context: AuditCtx) -> StaffService:
    return request.app.state.staff_service(session, context)


Staff = Annotated[StaffService, Depends(get_staff_service)]


def get_category_service(
    request: Request, session: DbSession, context: AuditCtx
) -> CategoryService:
    return request.app.state.category_service(session, context)


Categories = Annotated[CategoryService, Depends(get_category_service)]


def get_alias_admin(request: Request, session: DbSession, context: AuditCtx) -> AliasAdmin:
    return request.app.state.alias_admin(session, context)


Aliases = Annotated[AliasAdmin, Depends(get_alias_admin)]


def get_product_service(request: Request, session: DbSession, context: AuditCtx) -> ProductService:
    return request.app.state.product_service(session, context)


Products = Annotated[ProductService, Depends(get_product_service)]


def get_photo_service(request: Request, session: DbSession, context: AuditCtx) -> PhotoService:
    return request.app.state.photo_service(session, context)


Photos = Annotated[PhotoService, Depends(get_photo_service)]


def get_product_import_service(
    request: Request, session: DbSession, context: AuditCtx
) -> ProductImportService:
    return request.app.state.product_import_service(session, context)


ProductImports = Annotated[ProductImportService, Depends(get_product_import_service)]


def get_receiving_service(
    request: Request, session: DbSession, context: AuditCtx
) -> ReceivingService:
    return request.app.state.receiving_service(session, context)


Receiving = Annotated[ReceivingService, Depends(get_receiving_service)]


def get_stock_adjustment_service(
    request: Request, session: DbSession, context: AuditCtx
) -> StockAdjustmentService:
    return request.app.state.stock_adjustment_service(session, context)


StockAdjustments = Annotated[StockAdjustmentService, Depends(get_stock_adjustment_service)]


def get_stocktake_service(
    request: Request, session: DbSession, context: AuditCtx
) -> StocktakeService:
    return request.app.state.stocktake_service(session, context)


Stocktakes = Annotated[StocktakeService, Depends(get_stocktake_service)]


def get_stock_overview_service(
    request: Request, session: DbSession, context: AuditCtx
) -> StockOverviewService:
    return request.app.state.stock_overview_service(session, context)


StockOverview = Annotated[StockOverviewService, Depends(get_stock_overview_service)]


def get_sale_service(request: Request, session: DbSession, context: AuditCtx) -> SaleService:
    return request.app.state.sale_service(session, context)


Sales = Annotated[SaleService, Depends(get_sale_service)]


def get_shift_service(request: Request, session: DbSession, context: AuditCtx) -> ShiftService:
    return request.app.state.shift_service(session, context)


Shifts = Annotated[ShiftService, Depends(get_shift_service)]


def get_pos_service(request: Request, session: DbSession, context: AuditCtx) -> PosService:
    return request.app.state.pos_service(session, context)


Pos = Annotated[PosService, Depends(get_pos_service)]


def get_report_service(request: Request, session: DbSession, context: AuditCtx) -> ReportService:
    return request.app.state.report_service(session, context)


Reports = Annotated[ReportService, Depends(get_report_service)]


def bind_store(storefront: Any, store_id: str) -> None:
    storefront.request_store_id = store_id


def get_storefront_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> StorefrontService:
    service = request.app.state.storefront_service(session, context)
    bind_store(service, store)
    return service


Storefront = Annotated[StorefrontService, Depends(get_storefront_service)]


def get_customer_search(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> CustomerSearch:
    service = request.app.state.customer_search(session, context)
    bind_store(service.storefront, store)
    return service


Search = Annotated[CustomerSearch, Depends(get_customer_search)]


def get_cart_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> CartService:
    service = request.app.state.cart_service(session, context)
    bind_store(service.storefront, store)
    return service


Cart = Annotated[CartService, Depends(get_cart_service)]


def get_address_service(request: Request, session: DbSession, context: AuditCtx) -> AddressService:
    return request.app.state.address_service(session, context)


Addresses = Annotated[AddressService, Depends(get_address_service)]


def get_maps_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> MapsService:
    service = request.app.state.maps_service(session, context)
    bind_store(service.stores, store)
    return service


Maps = Annotated[MapsService, Depends(get_maps_service)]


def get_delivery_zone_service(
    request: Request, session: DbSession, context: AuditCtx
) -> DeliveryZoneService:
    return request.app.state.delivery_zone_service(session, context)


DeliveryZones = Annotated[DeliveryZoneService, Depends(get_delivery_zone_service)]


def get_cart_delivery_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> CartDeliveryService:
    service = request.app.state.cart_delivery_service(session, context)
    bind_store(service.cart.storefront, store)
    return service


CartDelivery = Annotated[CartDeliveryService, Depends(get_cart_delivery_service)]


def get_order_placement_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> OrderPlacementService:
    service = request.app.state.order_placement_service(session, context)
    bind_store(service.cart.storefront, store)
    return service


OrderPlacement = Annotated[OrderPlacementService, Depends(get_order_placement_service)]


def get_order_status_service(
    request: Request, session: DbSession, context: AuditCtx
) -> OrderStatusService:
    return request.app.state.order_status_service(session, context)


OrderStatuses = Annotated[OrderStatusService, Depends(get_order_status_service)]


def get_picking_service(request: Request, session: DbSession, context: AuditCtx) -> PickingService:
    return request.app.state.picking_service(session, context)


Picking = Annotated[PickingService, Depends(get_picking_service)]


def get_delivery_service(
    request: Request, session: DbSession, context: AuditCtx
) -> DeliveryService:
    return request.app.state.delivery_service(session, context)


Deliveries = Annotated[DeliveryService, Depends(get_delivery_service)]


def get_yandex_estimator(
    request: Request, session: DbSession, context: AuditCtx
) -> YandexEstimator:
    return request.app.state.yandex_estimator(session, context)


YandexEstimates = Annotated[YandexEstimator, Depends(get_yandex_estimator)]


def get_payment_service(request: Request, session: DbSession, context: AuditCtx) -> PaymentService:
    return request.app.state.payment_service(session, context)


Payments = Annotated[PaymentService, Depends(get_payment_service)]


def get_buy_again_service(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> BuyAgainService:
    service = request.app.state.buy_again_service(session, context)
    bind_store(service.cart.storefront, store)
    return service


BuyAgain = Annotated[BuyAgainService, Depends(get_buy_again_service)]


def get_board_service(request: Request, session: DbSession, context: AuditCtx) -> BoardService:
    return request.app.state.board_service(session, context)


Boards = Annotated[BoardService, Depends(get_board_service)]


def get_new_orders_service(request: Request, session: DbSession) -> NewOrdersService:
    return request.app.state.new_orders_service(session)


NewOrdersQuery = Annotated[NewOrdersService, Depends(get_new_orders_service)]


def get_order_chat_service(request: Request, session: DbSession) -> OrderChatService:
    return request.app.state.order_chat_service(session)


OrderChat = Annotated[OrderChatService, Depends(get_order_chat_service)]


def get_operator_console(
    request: Request, session: DbSession, context: AuditCtx, store: RequestStore
) -> OperatorConsole:
    service = request.app.state.operator_console(session, context)
    bind_store(service.proposals.placement.cart.storefront, store)
    return service


Consoles = Annotated[OperatorConsole, Depends(get_operator_console)]


def get_dashboard_service(
    request: Request, session: DbSession, context: AuditCtx
) -> DashboardService:
    return request.app.state.dashboard_service(session, context)


DashboardSvc = Annotated[DashboardService, Depends(get_dashboard_service)]
