import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.api.addresses.router import public_router as public_maps_router
from app.api.addresses.router import router as addresses_router
from app.api.admin.aliases import router as aliases_router
from app.api.admin.audit import router as audit_router
from app.api.admin.categories import router as categories_router
from app.api.admin.couriers import router as admin_couriers_router
from app.api.admin.dashboard import router as dashboard_router
from app.api.admin.dev import router as dev_router
from app.api.admin.flags import router as admin_flags_router
from app.api.admin.orders import router as admin_orders_router
from app.api.admin.payments import router as admin_payments_router
from app.api.admin.product_import import install_import_handlers
from app.api.admin.product_import import router as product_import_router
from app.api.admin.products import router as products_router
from app.api.admin.receiving import receipts_router, suppliers_router
from app.api.admin.reports import reports_router
from app.api.admin.settings import router as settings_router
from app.api.admin.staff import router as staff_router
from app.api.admin.stock import stock_router
from app.api.admin.stock_alerts import stock_alerts_router
from app.api.admin.stocktakes import stocktakes_router
from app.api.admin.telegram import router as admin_telegram_router
from app.api.auth.router import public_router as public_telegram_router
from app.api.auth.router import router as auth_router
from app.api.brand import admin_router as brand_admin_router
from app.api.brand import public_router as brand_public_router
from app.api.cart.router import router as cart_router
from app.api.catalog.router import router as catalog_router
from app.api.click import ClickThrottle, click_router
from app.api.delivery.router import admin_router as delivery_admin_router
from app.api.delivery.router import cart_router as delivery_cart_router
from app.api.delivery.router import public_router as delivery_public_router
from app.api.delivery_link import router as delivery_link_router
from app.api.errors import install_error_handlers
from app.api.files import router as files_router
from app.api.flags import router as flags_router
from app.api.health import router as health_router
from app.api.impersonation import ImpersonationAuditMiddleware
from app.api.impersonation import router as impersonation_router
from app.api.internal import router as internal_router
from app.api.orders.router import checkout_router
from app.api.orders.router import router as orders_router
from app.api.payme import payme_router
from app.api.platform.router import router as platform_router
from app.api.request_marker import HttpRequestMarkerMiddleware
from app.api.staff.barcodes import router as staff_barcodes_router
from app.api.staff.chat import router as staff_chat_router
from app.api.staff.courier import router as staff_courier_router
from app.api.staff.new_orders import router as staff_new_orders_router
from app.api.staff.operations import router as staff_operations_router
from app.api.staff.picking import router as staff_picking_router
from app.api.staff.pos import router as staff_pos_router
from app.api.staff.products import router as staff_products_router
from app.api.staff.sales import router as staff_sales_router
from app.api.staff.voice import router as staff_voice_router
from app.api.upload_limit import UploadLimitMiddleware
from app.api.voice.router import router as voice_router
from app.core.clock import Clock, SystemClock
from app.core.dev.service import DevService
from app.core.tenancy.certificates import CertificateHosts
from app.core.tenancy.resolver import (
    DEFAULT_TENANT_CACHE_SECONDS,
    TenantCache,
    TenantResolver,
)
from app.infra.accounts import (
    audit_service_factory,
    auth_service_factory,
    flags_service_factory,
    impersonation_service_factory,
    settings_service_factory,
    shop_token_reader,
    staff_service_factory,
    telegram_link_service_factory,
    telegram_status_factory,
)
from app.infra.addresses import address_service_factory, maps_service_factory
from app.infra.auth.passwords import Argon2Hasher
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.auth.tokens import JwtAccessTokens, JwtImpersonationTokens, JwtPlatformTokens
from app.infra.branding import brand_service_factory
from app.infra.catalog import (
    alias_admin_factory,
    build_file_storage,
    category_service_factory,
    customer_search_factory,
    photo_service_factory,
    product_import_service_factory,
    product_service_factory,
    storefront_service_factory,
)
from app.infra.couriers import (
    delivery_service_factory,
    dispatch_kick_factory,
    yandex_estimator_factory,
)
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.db.repos.accounts import SqlStoreRepo as TenantStoreRepo
from app.infra.db.repos.health import SqlHealthProbe
from app.infra.delivery import cart_delivery_service_factory, delivery_zone_service_factory
from app.infra.environment import ProcessEnvironment
from app.infra.images.logo import PillowLogoProcessor
from app.infra.images.pillow import PillowImageProcessor
from app.infra.inventory import (
    inventory_service_factory,
    receiving_service_factory,
    stock_adjustment_service_factory,
    stock_overview_service_factory,
    stocktake_service_factory,
)
from app.infra.kit.files import RepoKitFiles
from app.infra.log_redaction import install_token_redaction
from app.infra.messaging import MessengerPool, raw_bot_token, token_state
from app.infra.order_chat import order_chat_service_factory
from app.infra.order_placement import (
    buy_again_service_factory,
    order_placement_service_factory,
    order_status_service_factory,
)
from app.infra.orders import cart_service_factory
from app.infra.payments import (
    board_service_factory,
    click_callbacks_factory,
    new_orders_service_factory,
    payme_callbacks_factory,
    payment_service_factory,
)
from app.infra.picking import picking_service_factory
from app.infra.platform import platform_service_factory
from app.infra.reports import dashboard_service_factory, report_service_factory
from app.infra.sales import pos_service_factory, sale_service_factory, shift_service_factory
from app.infra.stock_alerts import alert_requests_factory, alert_service_factory
from app.infra.voice import llm_adapters_state, stt_adapters_state, tts_selector
from app.infra.voice_proposals import (
    app_voice_factory,
    operator_console_factory,
    proposal_service_factory,
    readback_service_factory,
)
from app.seed import seed_owner_safely, seed_platform_admin_safely
from app.settings import AppSettings, get_settings, trusted_proxies, usable_secret_key
from app.version import app_version

logger = logging.getLogger("app.main")


def install_trusted_proxies(application: FastAPI, raw: str) -> bool:
    hosts = trusted_proxies(raw)
    if not hosts:
        return False
    application.add_middleware(ProxyHeadersMiddleware, trusted_hosts=hosts)
    return True


def resolve_secret_key(settings: AppSettings, secret_key: str | None) -> str:
    key = secret_key or settings.secret_key
    if settings.secure_cookies:
        if not key:
            raise RuntimeError("SECRET_KEY must be set outside dev and test")
        if not usable_secret_key(key):
            raise RuntimeError("SECRET_KEY must be a random string of at least 32 bytes")
        return key
    if key:
        return key
    logger.warning("SECRET_KEY is not set; using a random key, sessions end on restart")
    return secrets.token_urlsafe(32)


def create_app(
    database_url: str | None = None,
    secret_key: str | None = None,
    clock: Clock | None = None,
    settings: AppSettings | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    engine = build_engine(database_url or settings.database_url)
    clock = clock or SystemClock()
    key = resolve_secret_key(settings, secret_key)
    access_tokens = JwtAccessTokens(key)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if settings.seed_on_startup:
            await seed_owner_safely(
                application.state.unit_of_work, application.state.auth_service, settings
            )
            await seed_platform_admin_safely(
                application.state.unit_of_work, application.state.platform_service, settings
            )
        install_token_redaction(
            (raw_bot_token(),), ("", "uvicorn", "uvicorn.error", "uvicorn.access")
        )
        yield
        await application.state.messengers.close()
        await engine.dispose()

    application = FastAPI(title="Yetkaz", version=app_version(), lifespan=lifespan)
    application.state.engine = engine
    application.state.unit_of_work = unit_of_work_factory(build_session_factory(engine))
    application.state.clock = clock
    application.state.access_tokens = access_tokens
    application.state.secure_cookies = settings.secure_cookies
    tenant_cache = TenantCache(
        ttl=0 if settings.app_env == "test" else DEFAULT_TENANT_CACHE_SECONDS
    )
    application.state.tenant_cache = tenant_cache
    application.state.store_repo = lambda session: TenantStoreRepo(session, tenant_cache)
    application.state.tenant_resolver = lambda session: TenantResolver(
        TenantStoreRepo(session),
        settings.platform_base_domain,
        settings.tenant_fallback_slug,
        tenant_cache,
        settings.platform_host,
    )
    application.state.certificate_hosts = lambda session: CertificateHosts(
        TenantStoreRepo(session),
        settings.site_address,
        settings.platform_base_domain,
        settings.platform_host,
    )
    hasher = Argon2Hasher()
    throttle = InMemoryLoginThrottle()
    application.state.auth_service = auth_service_factory(hasher, access_tokens, clock, throttle)
    application.state.staff_service = staff_service_factory(hasher, clock)
    application.state.platform_host = settings.platform_host
    application.state.platform_service = platform_service_factory(
        hasher,
        JwtPlatformTokens(key),
        clock,
        InMemoryLoginThrottle(),
        tenant_cache,
        settings.platform_base_domain,
        settings.platform_host,
    )
    application.state.telegram_link_service = telegram_link_service_factory(clock, throttle)
    application.state.category_service = category_service_factory(clock)
    application.state.alias_admin = alias_admin_factory(clock)
    application.state.product_service = product_service_factory(clock)
    application.state.storefront_service = storefront_service_factory(clock)
    application.state.customer_search = customer_search_factory(clock, InMemoryLoginThrottle())
    application.state.cart_service = cart_service_factory(clock, InMemoryLoginThrottle())
    application.state.address_service = address_service_factory(clock)
    application.state.maps_service = maps_service_factory(clock)
    application.state.delivery_zone_service = delivery_zone_service_factory(clock)
    application.state.cart_delivery_service = cart_delivery_service_factory(clock)
    application.state.inventory_service = inventory_service_factory(clock)
    application.state.receiving_service = receiving_service_factory(clock)
    application.state.stock_adjustment_service = stock_adjustment_service_factory(clock)
    application.state.stocktake_service = stocktake_service_factory(clock)
    application.state.stock_overview_service = stock_overview_service_factory(clock)
    application.state.sale_service = sale_service_factory(clock)
    application.state.shift_service = shift_service_factory(clock)
    application.state.pos_service = pos_service_factory(clock)
    application.state.order_placement_service = order_placement_service_factory(clock)
    application.state.buy_again_service = buy_again_service_factory(clock)
    application.state.order_status_service = order_status_service_factory(clock)
    application.state.picking_service = picking_service_factory(clock)
    application.state.delivery_service = delivery_service_factory(clock)
    application.state.yandex_estimator = yandex_estimator_factory(clock)
    application.state.payment_service = payment_service_factory(clock)
    application.state.click_callbacks = click_callbacks_factory(clock)
    application.state.click_throttle = ClickThrottle()
    application.state.delivery_link_throttle = ClickThrottle()
    application.state.payme_callbacks = payme_callbacks_factory(clock)
    application.state.payme_throttle = ClickThrottle()
    application.state.board_service = board_service_factory(clock)
    application.state.new_orders_service = new_orders_service_factory()
    application.state.report_service = report_service_factory(clock)
    application.state.dashboard_service = dashboard_service_factory(clock)
    application.state.messengers = MessengerPool(
        shop_token_reader(application.state.unit_of_work, clock)
    )
    application.state.telegram_status = telegram_status_factory(clock)
    application.state.alert_service = alert_service_factory(clock)
    application.state.alert_requests = alert_requests_factory(clock)
    application.state.product_import_service = product_import_service_factory(clock)
    file_storage = build_file_storage(settings.file_storage, settings.files_dir)
    images = PillowImageProcessor()
    application.state.file_storage = file_storage
    application.state.order_chat_service = order_chat_service_factory(clock, file_storage)
    application.state.operator_console = operator_console_factory(clock, file_storage)
    application.state.app_voice = app_voice_factory(clock, file_storage)
    application.state.proposal_service = proposal_service_factory(clock)
    application.state.readback = readback_service_factory(clock, tts_selector())
    application.state.photo_service = photo_service_factory(clock, file_storage, images)
    application.state.brand_service = brand_service_factory(
        clock, file_storage, PillowLogoProcessor()
    )
    application.state.audit_service = audit_service_factory(clock)
    application.state.settings_service = settings_service_factory(clock)
    application.state.dispatch_kick = dispatch_kick_factory(clock)
    application.state.flags_service = flags_service_factory(clock)
    application.state.impersonation_service = impersonation_service_factory(
        JwtImpersonationTokens(key), clock
    )
    application.state.app_env = settings.app_env
    application.state.health_probe = SqlHealthProbe
    application.state.dev_service = DevService(
        RepoKitFiles(settings.repo_dir),
        clock,
        ProcessEnvironment(),
        secret_states={"telegram.bot_token": token_state},
        adapters={
            "clock": type(clock).__name__,
            "password_hasher": type(hasher).__name__,
            "access_tokens": type(access_tokens).__name__,
            "impersonation_tokens": JwtImpersonationTokens.__name__,
            "login_throttle": type(throttle).__name__,
            "environment": ProcessEnvironment.__name__,
            "kit_files": RepoKitFiles.__name__,
            "file_storage": type(file_storage).__name__,
            "image_processor": type(images).__name__,
            "messenger": type(application.state.messengers).__name__,
            "speech_to_text": stt_adapters_state(ProcessEnvironment()),
            "llm": llm_adapters_state(ProcessEnvironment()),
        },
    )
    application.add_middleware(ImpersonationAuditMiddleware)
    application.add_middleware(UploadLimitMiddleware)
    application.add_middleware(HttpRequestMarkerMiddleware)
    install_error_handlers(application)
    install_import_handlers(application)
    application.include_router(health_router)
    application.include_router(internal_router)
    application.include_router(platform_router)
    application.include_router(click_router)
    application.include_router(payme_router)
    application.include_router(auth_router)
    application.include_router(public_telegram_router)
    application.include_router(audit_router)
    application.include_router(settings_router)
    application.include_router(admin_telegram_router)
    application.include_router(admin_flags_router)
    application.include_router(staff_router)
    application.include_router(categories_router)
    application.include_router(aliases_router)
    application.include_router(product_import_router)
    application.include_router(products_router)
    application.include_router(suppliers_router)
    application.include_router(receipts_router)
    application.include_router(stock_alerts_router)
    application.include_router(stock_router)
    application.include_router(stocktakes_router)
    application.include_router(reports_router)
    application.include_router(dashboard_router)
    application.include_router(catalog_router)
    application.include_router(cart_router)
    application.include_router(addresses_router)
    application.include_router(public_maps_router)
    application.include_router(delivery_admin_router)
    application.include_router(delivery_cart_router)
    application.include_router(delivery_public_router)
    application.include_router(delivery_link_router)
    application.include_router(orders_router)
    application.include_router(checkout_router)
    application.include_router(staff_barcodes_router)
    application.include_router(staff_products_router)
    application.include_router(staff_sales_router)
    application.include_router(staff_pos_router)
    application.include_router(files_router)
    application.include_router(brand_public_router)
    application.include_router(brand_admin_router)
    application.include_router(impersonation_router)
    application.include_router(flags_router)
    application.include_router(dev_router)
    application.include_router(admin_orders_router)
    application.include_router(staff_picking_router)
    application.include_router(staff_courier_router)
    application.include_router(admin_couriers_router)
    application.include_router(admin_payments_router)
    application.include_router(voice_router)
    application.include_router(staff_operations_router)
    application.include_router(staff_new_orders_router)
    application.include_router(staff_chat_router)
    application.include_router(staff_voice_router)
    # AI-CONTEXT: must stay the last add_middleware (outermost) so request.client.host is proxied
    install_trusted_proxies(application, settings.trusted_proxy_ips)
    return application


app = create_app()
