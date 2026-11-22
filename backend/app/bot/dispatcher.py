from aiogram import Dispatcher

from app.bot.routers import (
    addresses,
    cancels,
    couriers,
    customer,
    errors,
    link,
    proposals,
    substitutions,
    text_orders,
    voice,
)
from app.bot.services import BotServices


def build_dispatcher(services: BotServices) -> Dispatcher:
    dispatcher = Dispatcher(services=services)
    dispatcher.errors.register(errors.on_error)
    dispatcher.include_router(link.build_router())
    dispatcher.include_router(substitutions.build_router())
    dispatcher.include_router(cancels.build_router())
    dispatcher.include_router(proposals.build_router())
    dispatcher.include_router(couriers.build_router())
    dispatcher.include_router(addresses.build_router())
    dispatcher.include_router(voice.build_router())
    dispatcher.include_router(text_orders.build_router())
    dispatcher.include_router(customer.build_router())
    return dispatcher
