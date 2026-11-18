from aiogram import Dispatcher

from app.bot.routers import customer, link
from app.bot.services import BotServices


def build_dispatcher(services: BotServices) -> Dispatcher:
    dispatcher = Dispatcher(services=services)
    dispatcher.include_router(link.build_router())
    dispatcher.include_router(customer.build_router())
    return dispatcher
