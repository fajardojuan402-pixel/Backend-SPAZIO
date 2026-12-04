from datetime import datetime, timezone
from typing import List
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking, BookingStatus
from app.models.rating import Rating
from app.models.space import Space
from app.models.user import User
from app.schemas.rating import RatingCreate, RatingSummary


def resolve_rating_target(author_id: UUID, guest_id: UUID, host_id: UUID) -> UUID:
    """Devuelve a quién califica el autor dentro de una reserva.

    - Huésped (quien reservó) → califica al anfitrión del espacio.
    - Anfitrión → califica al huésped.
    Lanza 404 si el autor no participa en la reserva y 400 si huésped y anfitrión
    son la misma persona (no se permite la autocalificación).
    """
    if author_id not in (guest_id, host_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La reserva no existe o no participaste en ella.",
        )
    if guest_id == host_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes calificarte a ti mismo.",
        )
    return host_id if author_id == guest_id else guest_id


async def _get_booking_with_host(db: AsyncSession, booking_id: UUID):
    """Devuelve (reserva, host_id) o (None, None) si la reserva no existe."""
    result = await db.execute(
        select(Booking, Space.host_id)
        .join(Space, Space.id == Booking.space_id)
        .where(Booking.id == booking_id)
    )
    row = result.first()
    return (row[0], row[1]) if row else (None, None)


async def create_rating(
    db: AsyncSession, user_id: UUID, payload: RatingCreate
) -> Rating:
    # 1. La reserva debe existir y el usuario debe ser su huésped o el anfitrión
    booking, host_id = await _get_booking_with_host(db, payload.booking_id)
    if not booking:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La reserva no existe o no participaste en ella.",
        )
    target_user_id = resolve_rating_target(user_id, booking.user_id, host_id)

    # 2. Solo se califican reservas pagadas (CONFIRMED) cuyo periodo ya terminó
    if booking.status != BookingStatus.CONFIRMED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Solo se pueden calificar reservas confirmadas (estado actual: {booking.status.value}).",
        )
    if booking.end_time > datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se puede calificar una reserva cuando su periodo haya finalizado.",
        )

    # 3. Una calificación por autor y reserva (UNIQUE booking_id + author_id)
    duplicate = await db.execute(
        select(Rating.id).where(
            Rating.booking_id == booking.id, Rating.author_id == user_id
        )
    )
    if duplicate.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya calificaste esta reserva.",
        )

    new_rating = Rating(
        booking_id=booking.id,
        author_id=user_id,
        target_user_id=target_user_id,
        score=payload.score,
        comment=payload.comment,
    )
    db.add(new_rating)
    try:
        await db.commit()
    except IntegrityError:
        # Dos peticiones simultáneas pueden pasar el chequeo del paso 3;
        # la restricción UNIQUE de la BD es la garantía final.
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya calificaste esta reserva.",
        )
    await db.refresh(new_rating)
    return new_rating


async def list_ratings_for_booking(
    db: AsyncSession, booking_id: UUID, user_id: UUID
) -> List[Rating]:
    """Calificaciones de una reserva; solo visibles para sus participantes."""
    booking, host_id = await _get_booking_with_host(db, booking_id)
    if not booking or user_id not in (booking.user_id, host_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La reserva no existe o no participaste en ella.",
        )
    result = await db.execute(
        select(Rating)
        .where(Rating.booking_id == booking_id)
        .order_by(Rating.created_at.desc())
    )
    return result.scalars().all()


async def list_ratings_given(db: AsyncSession, user_id: UUID) -> List[Rating]:
    result = await db.execute(
        select(Rating)
        .where(Rating.author_id == user_id)
        .order_by(Rating.created_at.desc())
    )
    return result.scalars().all()


async def _ensure_user_exists(db: AsyncSession, user_id: UUID) -> None:
    result = await db.execute(select(User.id).where(User.id == user_id))
    if not result.first():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado."
        )


async def list_ratings_received(db: AsyncSession, user_id: UUID) -> List[Rating]:
    await _ensure_user_exists(db, user_id)
    result = await db.execute(
        select(Rating)
        .where(Rating.target_user_id == user_id)
        .order_by(Rating.created_at.desc())
    )
    return result.scalars().all()


async def get_user_rating_summary(db: AsyncSession, user_id: UUID) -> RatingSummary:
    await _ensure_user_exists(db, user_id)
    result = await db.execute(
        select(func.count(Rating.id), func.avg(Rating.score)).where(
            Rating.target_user_id == user_id
        )
    )
    total, average = result.one()
    return RatingSummary(
        user_id=user_id,
        total_ratings=total,
        average_score=round(float(average), 2) if average is not None else None,
    )
