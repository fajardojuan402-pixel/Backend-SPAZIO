from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.v1.deps import get_current_user
from app.models.user import User
from app.schemas.rating import RatingCreate, RatingResponse, RatingSummary
from app.services.rating_service import (
    create_rating,
    get_user_rating_summary,
    list_ratings_for_booking,
    list_ratings_given,
    list_ratings_received,
)

router = APIRouter()


@router.post("/", response_model=RatingResponse, status_code=status.HTTP_201_CREATED)
async def create_new_rating(
    payload: RatingCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Califica (1-5) al otro participante de una reserva confirmada y finalizada (RI-05).
    El huésped califica al anfitrión y el anfitrión al huésped; una sola vez por reserva.
    """
    return await create_rating(db=db, user_id=current_user.id, payload=payload)


# ⚠️ Las rutas fijas ('/me/...') SIEMPRE van antes que las dinámicas
@router.get("/me/given", response_model=List[RatingResponse])
async def list_my_given_ratings(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)
):
    """Lista las calificaciones que el usuario autenticado ha emitido."""
    return await list_ratings_given(db=db, user_id=current_user.id)


@router.get("/booking/{booking_id}", response_model=List[RatingResponse])
async def get_booking_ratings(
    booking_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Calificaciones de una reserva (solo para su huésped o el anfitrión)."""
    return await list_ratings_for_booking(
        db=db, booking_id=booking_id, user_id=current_user.id
    )


@router.get("/user/{user_id}", response_model=List[RatingResponse])
async def get_user_received_ratings(user_id: UUID, db: AsyncSession = Depends(get_db)):
    """Lista pública de las calificaciones recibidas por un usuario (reputación)."""
    return await list_ratings_received(db=db, user_id=user_id)


@router.get("/user/{user_id}/summary", response_model=RatingSummary)
async def get_user_ratings_summary(user_id: UUID, db: AsyncSession = Depends(get_db)):
    """Promedio y número total de calificaciones recibidas por un usuario."""
    return await get_user_rating_summary(db=db, user_id=user_id)
