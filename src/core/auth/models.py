from sqlalchemy import String, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from src.config.db.base import Base


class DeliveryTMSTenant(Base):
    __tablename__ = "delivery_tms_tenants"

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    api_key: Mapped[str] = mapped_column(
        String(512),
        nullable=False
    )
    
    tenant_id: Mapped[str] = mapped_column(
            String(512),
            nullable=False
        )

    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )