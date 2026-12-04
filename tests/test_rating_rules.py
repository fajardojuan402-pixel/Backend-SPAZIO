# tests/test_rating_rules.py
# Pruebas unitarias del módulo de calificaciones: no usan HTTP ni dependen de datos previos.
import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.rating import RatingCreate
from app.services.rating_service import resolve_rating_target

# --------------------------------------------------------------------------- #
# Unitarias: regla de destinatario y validación del schema (sin HTTP)
# --------------------------------------------------------------------------- #
GUEST_ID, HOST_ID, OUTSIDER_ID = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def test_guest_rates_host():
    assert resolve_rating_target(GUEST_ID, GUEST_ID, HOST_ID) == HOST_ID


def test_host_rates_guest():
    assert resolve_rating_target(HOST_ID, GUEST_ID, HOST_ID) == GUEST_ID


def test_outsider_cannot_rate():
    with pytest.raises(HTTPException) as exc:
        resolve_rating_target(OUTSIDER_ID, GUEST_ID, HOST_ID)
    assert exc.value.status_code == 404


def test_self_rating_is_rejected():
    with pytest.raises(HTTPException) as exc:
        resolve_rating_target(HOST_ID, HOST_ID, HOST_ID)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("score", [1, 5])
def test_schema_accepts_score_limits(score):
    assert RatingCreate(booking_id=uuid.uuid4(), score=score).score == score


@pytest.mark.parametrize("score", [0, 6, -1, 4.5, "4", True, None])
def test_schema_rejects_invalid_scores(score):
    with pytest.raises(ValidationError):
        RatingCreate(booking_id=uuid.uuid4(), score=score)


def test_schema_normalizes_comment():
    assert RatingCreate(booking_id=uuid.uuid4(), score=3, comment="  ok  ").comment == "ok"
    assert RatingCreate(booking_id=uuid.uuid4(), score=3, comment="   ").comment is None
    assert RatingCreate(booking_id=uuid.uuid4(), score=3).comment is None


def test_schema_rejects_too_long_comment():
    with pytest.raises(ValidationError):
        RatingCreate(booking_id=uuid.uuid4(), score=3, comment="x" * 1001)
    assert RatingCreate(booking_id=uuid.uuid4(), score=3, comment="x" * 1000)
