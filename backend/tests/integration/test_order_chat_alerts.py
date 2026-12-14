from contextlib import asynccontextmanager
from datetime import timedelta

from sqlalchemy import select, update

from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import ORDER_CHAT_ALERT
from app.core.messaging.fakes import FakeMessenger
from app.core.settings.registry import REGISTRY
from app.infra.db.models import JobRow, OrderRow, UserRow
from app.infra.order_chat import order_chat_alert_job
from app.infra.worker import worker_handlers
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f216_courier_api import assigned
from tests.integration.test_order_chat_api import OGG, say, setting, staff

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

OPERATOR, PICKER, CASHIER, IDLE_COURIER, COURIER, OWNER, CUSTOMER = range(9301, 9308)


class Scene:
    def __init__(self, application, db_session, store_id, clock, order_id, customer_id):
        self.application = application
        self.db_session = db_session
        self.store_id = store_id
        self.clock = clock
        self.order_id = order_id
        self.customer_id = customer_id
        self.messenger = FakeMessenger()
        self.handler = order_chat_alert_job(clock, self.messenger)

    @property
    def chat(self):
        return self.application.state.order_chat_service(self.db_session)

    async def link(self, username, telegram_id, locale="uz"):
        await self.db_session.execute(
            update(UserRow)
            .where(UserRow.store_id == self.store_id, UserRow.username == username)
            .values(telegram_id=telegram_id, locale=locale)
        )

    async def link_customer(self, telegram_id, locale="uz"):
        await self.db_session.execute(
            update(UserRow)
            .where(UserRow.id == self.customer_id)
            .values(telegram_id=telegram_id, locale=locale)
        )

    async def customer_says(self, text):
        message = await self.chat.send_text(
            self.store_id, self.customer_id, self.order_id, text, new_id()
        )
        return message.id

    async def customer_speaks(self):
        message = await self.chat.send_voice(
            self.store_id, self.customer_id, self.order_id, OGG, "audio/ogg", 2000, new_id()
        )
        return message.id

    async def run(self, message_id):
        @asynccontextmanager
        async def unit_of_work():
            yield self.db_session
            await self.db_session.flush()

        before = len(self.messenger.sent())
        context = JobContext(new_id(), self.store_id, 1, self.clock.now(), unit_of_work)
        await self.handler({"store_id": self.store_id, "message_id": message_id}, context)
        return self.messenger.sent()[before:]

    async def jobs(self):
        rows = await self.db_session.scalars(
            select(JobRow).where(JobRow.store_id == self.store_id, JobRow.kind == ORDER_CHAT_ALERT)
        )
        return sorted((row.payload["message_id"], row.dedupe_key, row.status) for row in rows)


async def scene(application, client, shop, store_id, db_session, clock):
    order, _ = await assigned(client, shop, store_id, db_session)
    customer_id = await db_session.scalar(
        select(OrderRow.customer_id).where(
            OrderRow.store_id == store_id, OrderRow.id == order["id"]
        )
    )
    made = Scene(application, db_session, store_id, clock, order["id"], str(customer_id))
    for username, roles, telegram_id, locale in (
        ("chatop", ["operator"], OPERATOR, "uz"),
        ("chatpick", ["picker"], PICKER, "ru"),
        ("chatcash", ["cashier"], CASHIER, "uz"),
        ("chatkur", ["courier"], IDLE_COURIER, "uz"),
    ):
        await f007.add_user(db_session, store_id, username, roles)
        await made.link(username, telegram_id, locale)
    await made.link("kur1", COURIER)
    return made, order


def chats(sent):
    return sorted(message.chat_id for message in sent)


async def test_sending_a_chat_message_enqueues_one_alert_job_in_the_same_transaction(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    first = await made.customer_says("Salom")
    reply = await say(client, staff(order), "Xo'p", "same")
    again = await say(client, staff(order), "Xo'p", "same")
    assert reply.json()["id"] == again.json()["id"]
    assert await made.jobs() == sorted(
        (message_id, f"order.chat_alert:{message_id}", "queued")
        for message_id in (first, reply.json()["id"])
    )


async def test_customer_message_alerts_operator_picker_and_the_assigned_courier(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    sent = await made.run(await made.customer_says("Non bormi?"))
    assert chats(sent) == [OPERATOR, PICKER, COURIER]
    texts = {message.chat_id: message.text for message in sent}
    assert texts[OPERATOR] == f"Buyurtma №{order['number']}: mijozdan xabar: Non bormi?"
    assert texts[PICKER] == f"Заказ №{order['number']}: сообщение от клиента: Non bormi?"
    assert {message.keyboard for message in sent} == {None}


async def test_owner_with_telegram_is_alerted_only_while_include_admins_is_on(
    application, client, shop, store_id, db_session, clock
):
    made, _ = await scene(application, client, shop, store_id, db_session, clock)
    await made.link("zara", OWNER)
    assert OWNER in chats(await made.run(await made.customer_says("Salom")))
    await setting(client, "orders.staff_alert_include_admins", False)
    clock.advance(timedelta(minutes=3))
    later = await made.run(await made.customer_says("Yana"))
    assert chats(later) == [OPERATOR, PICKER, COURIER]


async def test_second_customer_message_inside_two_minutes_does_not_alert_but_a_later_one_does(
    application, client, shop, store_id, db_session, clock
):
    made, _ = await scene(application, client, shop, store_id, db_session, clock)
    first = await made.customer_says("1")
    assert len(await made.run(first)) == 3
    clock.advance(timedelta(seconds=90))
    assert await made.run(await made.customer_says("2")) == []
    assert len(await made.run(first)) == 3
    clock.advance(timedelta(seconds=121))
    assert chats(await made.run(await made.customer_says("3"))) == [OPERATOR, PICKER, COURIER]


async def test_customer_message_already_read_by_staff_does_not_alert(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    message_id = await made.customer_says("Salom")
    assert (await client.get(staff(order))).status_code == 200
    assert await made.run(message_id) == []


async def test_staff_alert_setting_off_sends_nothing_to_staff(
    application, client, shop, store_id, db_session, clock
):
    made, _ = await scene(application, client, shop, store_id, db_session, clock)
    await setting(client, "chat.staff_alert_enabled", False)
    assert await made.run(await made.customer_says("Salom")) == []


async def test_voice_message_alert_names_it_and_long_text_is_cut_to_300_characters(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    spoken = {m.chat_id: m.text for m in await made.run(await made.customer_speaks())}
    assert spoken[OPERATOR] == f"Buyurtma №{order['number']}: mijozdan xabar: ovozli xabar"
    assert spoken[PICKER] == (
        f"Заказ №{order['number']}: сообщение от клиента: голосовое сообщение"
    )
    clock.advance(timedelta(minutes=3))
    long = {m.chat_id: m.text for m in await made.run(await made.customer_says("a" * 400))}
    assert long[OPERATOR] == f"Buyurtma №{order['number']}: mijozdan xabar: " + "a" * 300


async def test_store_message_reaches_a_customer_with_telegram_with_the_view_order_button(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    await setting(client, "telegram.webapp_url", "https://shop.example/app")
    reply = (await say(client, staff(order), "Yo'ldamiz")).json()["id"]
    assert await made.run(reply) == []
    await made.link_customer(CUSTOMER, "ru")
    (sent,) = await made.run(reply)
    assert sent.chat_id == CUSTOMER
    assert sent.text == f"Заказ №{order['number']}: сообщение от магазина: Yo'ldamiz"
    ((button,),) = sent.keyboard.rows
    assert button.webapp_url == f"https://shop.example/app/orders/{order['id']}"
    assert button.text == REGISTRY["notify.view_button_ru"].default


async def test_store_message_in_uzbek_uses_the_uzbek_template(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    await made.link_customer(CUSTOMER)
    (sent,) = await made.run((await say(client, staff(order), "Tayyor")).json()["id"])
    assert sent.text == f"Buyurtma №{order['number']}: do\u2018kondan xabar: Tayyor"


async def test_store_message_already_read_by_the_customer_does_not_alert(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    await made.link_customer(CUSTOMER)
    reply = (await say(client, staff(order), "Tayyor")).json()["id"]
    await made.chat.thread(store_id, made.customer_id, made.order_id)
    assert await made.run(reply) == []


async def test_customer_alert_setting_off_sends_nothing_to_the_customer(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    await made.link_customer(CUSTOMER)
    await setting(client, "chat.customer_alert_enabled", False)
    assert await made.run((await say(client, staff(order), "Tayyor")).json()["id"]) == []


async def test_unknown_message_id_alerts_nobody(
    application, client, shop, store_id, db_session, clock
):
    made, _ = await scene(application, client, shop, store_id, db_session, clock)
    assert await made.run(new_id()) == []


def test_chat_alert_handler_is_wired_for_the_worker_and_settings_are_registered(clock):
    handlers = worker_handlers(clock, FakeMessenger())
    assert handlers[ORDER_CHAT_ALERT].__module__ == "app.infra.order_chat"
    assert REGISTRY["chat.staff_alert_enabled"].default is True
    assert REGISTRY["chat.customer_alert_enabled"].default is True
    assert {
        REGISTRY[f"chat.{side}_alert_{locale}"].group
        for side in ("staff", "customer")
        for locale in ("uz", "ru")
    } == {"notifications"}
