from aiogram import Dispatcher

from app.bot.routers import customer
from app.bot.services import BotServices


def build_dispatcher(services: BotServices) -> Dispatcher:
    dispatcher = Dispatcher(services=services)
    dispatcher.include_router(customer.build_router())
    return dispatcher
