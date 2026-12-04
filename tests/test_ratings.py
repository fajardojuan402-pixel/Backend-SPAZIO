# tests/test_ratings.py
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.rating import Rating
from tests.helpers import (
    BOOKINGS_URL,
    PAYMENTS_URL,
    RATINGS_GIVEN_URL,
    RATINGS_URL,
    booking_payload,
    booking_ratings_url,
    cancel_url,
    payment_payload,
    rating_payload,
    slot,
    user_rating_summary_url,
    user_ratings_url,
)

pytestmark = pytest.mark.asyncio


async def rate(client, user, booking_id, score=5, comment="Excelente"):
    return await client.post(
        RATINGS_URL,
        json=rating_payload(booking_id, score, comment),
        headers=user["headers"],
    )


async def new_completed_booking(client, finish_booking, space_id, user, offset_days):
    """Crea, paga y finaliza una reserva adicional (slot distinto para no chocar)."""
    start, end = slot(offset=timedelta(days=offset_days))
    r = await client.post(
        BOOKINGS_URL,
        json=booking_payload(space_id, start, end),
        headers=user["headers"],
    )
    assert r.status_code == 201, r.text
    booking = r.json()
    p = await client.post(
        PAYMENTS_URL, json=payment_payload(booking["id"]), headers=user["headers"]
    )
    assert p.status_code == 200, p.text
    await finish_booking(booking["id"], days_ago=offset_days)
    return booking


# --------------------------------------------------------------------------- #
# Crear calificaciones (casos exitosos)
# --------------------------------------------------------------------------- #
async def test_guest_rates_host_of_completed_booking(
    async_client, completed_booking, guest, host, db_session
):
    r = await rate(async_client, guest, completed_booking["id"], 4, "Muy buen sitio")

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["booking_id"] == completed_booking["id"]
    assert body["author_id"] == guest["id"]
    assert body["target_user_id"] == host["id"]
    assert body["score"] == 4
    assert body["comment"] == "Muy buen sitio"

    stored = (
        await db_session.execute(select(Rating).where(Rating.id == uuid.UUID(body["id"])))
    ).scalar_one()
    assert stored.score == 4


async def test_host_rates_guest_of_completed_booking(
    async_client, completed_booking, guest, host
):
    r = await rate(async_client, host, completed_booking["id"], 5)
    assert r.status_code == 201, r.text
    assert r.json()["author_id"] == host["id"]
    assert r.json()["target_user_id"] == guest["id"]


async def test_both_participants_can_rate_same_booking(
    async_client, completed_booking, guest, host
):
    assert (await rate(async_client, guest, completed_booking["id"], 5)).status_code == 201
    assert (await rate(async_client, host, completed_booking["id"], 3)).status_code == 201

    r = await async_client.get(
        booking_ratings_url(completed_booking["id"]), headers=guest["headers"]
    )
    assert r.status_code == 200
    assert sorted(x["score"] for x in r.json()) == [3, 5]


async def test_rating_without_comment_or_blank_comment_stores_null(
    async_client, completed_booking, guest, host
):
    r1 = await rate(async_client, guest, completed_booking["id"], 5, comment=None)
    r2 = await rate(async_client, host, completed_booking["id"], 5, comment="   ")
    assert r1.status_code == r2.status_code == 201
    assert r1.json()["comment"] is None
    assert r2.json()["comment"] is None


# --------------------------------------------------------------------------- #
# Reglas de negocio y errores
# --------------------------------------------------------------------------- #
async def test_duplicate_rating_returns_409(async_client, completed_booking, guest):
    assert (await rate(async_client, guest, completed_booking["id"])).status_code == 201
    again = await rate(async_client, guest, completed_booking["id"], 1)
    assert again.status_code == 409


async def test_cannot_rate_pending_booking(async_client, pending_booking, guest):
    r = await rate(async_client, guest, pending_booking["id"])
    assert r.status_code == 400


async def test_cannot_rate_confirmed_booking_not_finished(
    async_client, confirmed_booking, guest
):
    r = await rate(async_client, guest, confirmed_booking["id"])
    assert r.status_code == 400


async def test_cannot_rate_cancelled_booking(
    async_client, confirmed_booking, guest, finish_booking
):
    c = await async_client.post(
        cancel_url(confirmed_booking["id"]), headers=guest["headers"]
    )
    assert c.status_code == 200, c.text
    await finish_booking(confirmed_booking["id"])
    r = await rate(async_client, guest, confirmed_booking["id"])
    assert r.status_code == 400


async def test_outsider_cannot_rate_booking(async_client, completed_booking, other_guest):
    r = await rate(async_client, other_guest, completed_booking["id"])
    assert r.status_code == 404


async def test_rating_nonexistent_booking_returns_404(async_client, guest):
    r = await rate(async_client, guest, uuid.uuid4())
    assert r.status_code == 404


@pytest.mark.parametrize("score", [0, 6, 4.5, "5", None])
async def test_invalid_score_returns_422(async_client, completed_booking, guest, score):
    r = await rate(async_client, guest, completed_booking["id"], score)
    assert r.status_code == 422


async def test_too_long_comment_returns_422(async_client, completed_booking, guest):
    r = await rate(async_client, guest, completed_booking["id"], 5, "x" * 1001)
    assert r.status_code == 422


async def test_target_user_id_in_payload_is_ignored(
    async_client, completed_booking, guest, host, other_guest
):
    """Un cliente malicioso no puede elegir a quién califica."""
    payload = {**rating_payload(completed_booking["id"]), "target_user_id": other_guest["id"]}
    r = await async_client.post(RATINGS_URL, json=payload, headers=guest["headers"])
    assert r.status_code == 201
    assert r.json()["target_user_id"] == host["id"]


async def test_create_rating_requires_authentication(async_client, completed_booking):
    r = await async_client.post(RATINGS_URL, json=rating_payload(completed_booking["id"]))
    assert r.status_code in (401, 403)


async def test_database_enforces_score_range(
    db_session, completed_booking, guest, host
):
    """El CHECK (score BETWEEN 1 AND 5) del schema.sql protege aunque se salte la API."""
    db_session.add(
        Rating(
            booking_id=uuid.UUID(completed_booking["id"]),
            author_id=uuid.UUID(guest["id"]),
            target_user_id=uuid.UUID(host["id"]),
            score=6,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


# --------------------------------------------------------------------------- #
# Consultas
# --------------------------------------------------------------------------- #
async def test_booking_ratings_hidden_from_outsiders(
    async_client, completed_booking, guest, other_guest
):
    await rate(async_client, guest, completed_booking["id"])
    r = await async_client.get(
        booking_ratings_url(completed_booking["id"]), headers=other_guest["headers"]
    )
    assert r.status_code == 404


async def test_list_my_given_ratings(async_client, completed_booking, guest, host):
    await rate(async_client, guest, completed_booking["id"], 4)

    mine = await async_client.get(RATINGS_GIVEN_URL, headers=guest["headers"])
    assert mine.status_code == 200
    assert [x["score"] for x in mine.json()] == [4]

    theirs = await async_client.get(RATINGS_GIVEN_URL, headers=host["headers"])
    assert theirs.json() == []


async def test_summary_without_ratings(async_client, host):
    r = await async_client.get(user_rating_summary_url(host["id"]))
    assert r.status_code == 200
    assert r.json() == {"user_id": host["id"], "total_ratings": 0, "average_score": None}


async def test_received_ratings_and_average(
    async_client,
    completed_booking,
    bookable_space,
    guest,
    other_guest,
    host,
    finish_booking,
):
    second = await new_completed_booking(
        async_client, finish_booking, bookable_space["id"], other_guest, offset_days=4
    )
    await rate(async_client, guest, completed_booking["id"], 5)
    await rate(async_client, other_guest, second["id"], 4)
    await rate(async_client, host, completed_booking["id"], 1)  # va para guest, no host

    received = await async_client.get(user_ratings_url(host["id"]))
    assert received.status_code == 200
    assert sorted(x["score"] for x in received.json()) == [4, 5]

    summary = await async_client.get(user_rating_summary_url(host["id"]))
    assert summary.json()["total_ratings"] == 2
    assert summary.json()["average_score"] == 4.5


async def test_unknown_user_returns_404(async_client):
    unknown = uuid.uuid4()
    assert (await async_client.get(user_ratings_url(unknown))).status_code == 404
    assert (await async_client.get(user_rating_summary_url(unknown))).status_code == 404
