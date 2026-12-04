from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

MIN_SCORE = 1
MAX_SCORE = 5
MAX_COMMENT_LENGTH = 1000


# --- Schemas para Calificaciones (RI-05) ---
class RatingCreate(BaseModel):
    booking_id: UUID
    # strict: rechaza 4.5, "4" o true; solo enteros reales entre 1 y 5
    score: int = Field(..., ge=MIN_SCORE, le=MAX_SCORE, strict=True)
    comment: Optional[str] = Field(default=None, max_length=MAX_COMMENT_LENGTH)
    # target_user_id NO se recibe: el servicio lo deduce de la reserva para que
    # nadie pueda calificar a un usuario ajeno a ella.

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        return v or None  # Un comentario vacío o solo con espacios se guarda como NULL


class RatingResponse(BaseModel):
    id: UUID
    booking_id: UUID
    author_id: UUID
    target_user_id: UUID
    score: int
    comment: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RatingSummary(BaseModel):
    """Reputación agregada de un usuario."""

    user_id: UUID
    total_ratings: int
    average_score: Optional[float] = None  # None si aún no tiene calificaciones
