from uuid import uuid4
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class Rating(Base):
    """Calificación de un participante de una reserva hacia el otro (RI-05).

    El huésped califica al anfitrión del espacio y viceversa; cada autor solo
    puede calificar una vez por reserva (UNIQUE booking_id + author_id).
    """

    __tablename__ = "ratings"
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5", name="ratings_score_check"),
        UniqueConstraint("booking_id", "author_id", name="unique_booking_rating"),
    )

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    booking_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("bookings.id", ondelete="CASCADE"),
        nullable=False,
    )
    author_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    target_user_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    score = Column(Integer, nullable=False)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones de solo lectura (many-to-one); no se agregan back_populates en
    # Booking/User para no alterar sus cascadas: el borrado lo resuelve la FK
    # ON DELETE CASCADE de booking_id en la BD.
    booking = relationship("Booking")
    author = relationship("User", foreign_keys=[author_id])
    target_user = relationship("User", foreign_keys=[target_user_id])
