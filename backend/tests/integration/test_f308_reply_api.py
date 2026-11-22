from contextlib import asynccontextmanager

from sqlalchemy import select

from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_OPERATOR_REPLY
from app.core.messaging.fakes import FakeMessenger
from app.infra.db.models import AuditLogRow, JobRow, StoreRow, VoiceRequestRow
from app.infra.voice_proposals import operator_reply_job
from tests.integration import test_f007_auth_api as f007
from tests.integration import test_f306_operator_api as f306
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f220_operations_api import orders_placed

clock = f306.clock
application = f306.application
client = f306.client
store_id = f306.store_id
shop = f306.shop

BASE = f306.BASE


async def chat_waiting(db_session, store_id, user_id):
    request_id = await f306.waiting(db_session, store_id, user_id)
    row = await db_session.get(VoiceRequestRow, request_id)
    row.error = "chat_message"
    await db_session.flush()
    return request_id


async def test_reply_is_409_when_the_request_is_not_a_chat_message(
    client, shop, store_id, db_session
):
    ali = await f306.customer(db_session, store_id)
    request_id = await f306.waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper8", ["operator"])
    response = await client.post(reply_url(request_id), json={"text": "Salom"})
    assert response.status_code == 409
    assert response.json()["code"] == "voice.reply_not_chat"


def reply_url(request_id):
    return f"{BASE}/requests/{request_id}/reply"


async def reply_jobs(db_session, store_id):
    return list(
        await db_session.scalars(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_OPERATOR_REPLY)
        )
    )


async def test_reply_needs_operator_roles_and_a_session(client, shop, store_id, db_session):
    _, customer_cookies = await orders_placed(client, shop, 1)
    ali = await f306.customer(db_session, store_id)
    request_id = await chat_waiting(db_session, store_id, ali)
    client.cookies.update(customer_cookies)
    assert (await client.post(reply_url(request_id), json={"text": "Ha"})).status_code == 403
    for username, roles in (("pick8", ["picker"]), ("kur8", ["courier"])):
        await as_staff(client, db_session, store_id, username, roles)
        response = await client.post(reply_url(request_id), json={"text": "Ha"})
        assert response.status_code == 403, username
    client.cookies.clear()
    assert (await client.post(reply_url(request_id), json={"text": "Ha"})).status_code == 401
    assert await reply_jobs(db_session, store_id) == []


async def test_reply_to_a_request_of_another_store_is_not_found(client, shop, store_id, db_session):
    other = new_id()
    db_session.add(StoreRow(id=other, name="Boshqa", slug=f"b{other[-8:]}"))
    await db_session.flush()
    ali = await f306.customer(db_session, other)
    request_id = await chat_waiting(db_session, other, ali)
    await as_staff(client, db_session, store_id, "oper8", ["operator"])
    assert (await client.post(reply_url(request_id), json={"text": "Ha"})).status_code == 404
    assert await reply_jobs(db_session, other) == []


async def test_empty_blank_and_too_long_replies_get_422(client, shop, store_id, db_session):
    ali = await f306.customer(db_session, store_id)
    request_id = await chat_waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper8", ["operator"])
    for body in ({"text": ""}, {"text": "   "}, {"text": "a" * 1001}, {}):
        response = await client.post(reply_url(request_id), json=body)
        assert response.status_code == 422, (body, response.text)
    row = await db_session.get(VoiceRequestRow, request_id)
    await db_session.refresh(row)
    assert row.status == "needs_operator"
    assert await reply_jobs(db_session, store_id) == []


async def test_reply_is_409_when_claimed_by_another_operator_or_not_waiting(
    client, shop, store_id, db_session
):
    ali = await f306.customer(db_session, store_id)
    request_id = await chat_waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper8", ["operator"])
    assert (await client.post(f"{BASE}/requests/{request_id}/claim", json={})).status_code == 200
    await as_staff(client, db_session, store_id, "oper9", ["operator"])
    claimed = await client.post(reply_url(request_id), json={"text": "Ha"})
    assert claimed.status_code == 409, claimed.text
    client.cookies.clear()
    assert (await f007.login(client, "oper8")).status_code == 200
    assert (await client.post(reply_url(request_id), json={"text": "Ha"})).status_code == 200
    again = await client.post(reply_url(request_id), json={"text": "Yana"})
    assert again.status_code == 409, again.text
    assert len(await reply_jobs(db_session, store_id)) == 1


async def test_reply_discards_as_answered_audits_and_queues_one_send(
    client, shop, store_id, db_session, clock
):
    ali = await f306.customer(db_session, store_id)
    request_id = await chat_waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper8", ["operator"])
    response = await client.post(reply_url(request_id), json={"text": "  Ha, bepul.  "})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "discarded"
    assert response.json()["reason"] == "dismissed:answered"
    queue = (await client.get(f"{BASE}/queue")).json()
    assert request_id not in [i["id"] for i in queue["items"]]
    [audit] = list(
        await db_session.scalars(
            select(AuditLogRow).where(
                AuditLogRow.action == "voice.operator_replied", AuditLogRow.entity_id == request_id
            )
        )
    )
    assert audit.store_id == store_id
    assert audit.actor_id is not None
    assert audit.after["reason"] == "answered"
    [job] = await reply_jobs(db_session, store_id)
    assert job.payload == {"request_id": request_id, "text": "Ha, bepul."}

    @asynccontextmanager
    async def same_session():
        yield db_session

    messenger = FakeMessenger()
    context = JobContext(job.id, store_id, 1, clock.now(), same_session)
    await operator_reply_job(clock, messenger)(job.payload, context)
    assert [(m.chat_id, m.text) for m in messenger.sent()] == [(500, "Ha, bepul.")]
