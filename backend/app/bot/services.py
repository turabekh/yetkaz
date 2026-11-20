from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from app.core.accounts.address_drafts import AddressDraftService
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.delivery.courier_card import CourierTapService
from app.core.fulfilment.substitution_notify import SubstitutionTapService
from app.core.messaging.ports import Messenger
from app.core.orders.cancel_tap import OrderCancelTapService
from app.core.telegram.service import TelegramChatService
from app.core.voice.intake import VoiceIntakeService
from app.core.voice.proposal_message import ProposalTapService

ChatServiceScope = Callable[[], AbstractAsyncContextManager[TelegramChatService]]
LinkServiceScope = Callable[[], AbstractAsyncContextManager[TelegramLinkService]]
AddressDraftScope = Callable[[], AbstractAsyncContextManager[AddressDraftService]]
SubstitutionTapScope = Callable[[], AbstractAsyncContextManager[SubstitutionTapService]]
CourierTapScope = Callable[[], AbstractAsyncContextManager[CourierTapService]]
OrderCancelScope = Callable[[], AbstractAsyncContextManager[OrderCancelTapService]]
VoiceIntakeScope = Callable[[], AbstractAsyncContextManager[VoiceIntakeService]]
ProposalTapScope = Callable[[], AbstractAsyncContextManager[ProposalTapService]]


@dataclass(frozen=True)
class BotServices:
    chats: ChatServiceScope
    messenger: Messenger
    links: LinkServiceScope | None = None
    addresses: AddressDraftScope | None = None
    substitutions: SubstitutionTapScope | None = None
    couriers: CourierTapScope | None = None
    cancels: OrderCancelScope | None = None
    voice: VoiceIntakeScope | None = None
    proposals: ProposalTapScope | None = None
