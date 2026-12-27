import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from src.config.db.base import Base

Timestamp = DateTime(timezone=True)


class NDRFeed(Base):
    """Where NDRs come from for one TMS API key, and how far we have read them."""

    __tablename__ = "ndr_feeds"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tms_api_key: Mapped[str] = mapped_column(String(512), unique=True)
    # Part of the webhook URL. It proves the caller is the TMS and tells us the key.
    webhook_token: Mapped[str] = mapped_column(String(64), unique=True)
    webhook_url: Mapped[str | None] = mapped_column(String(512))

    # The next page to read. It returns to 1 after the last page.
    next_page: Mapped[int] = mapped_column(default=1)
    # True once every page has been read at least once.
    caught_up: Mapped[bool] = mapped_column(default=False)
    total: Mapped[int | None]  # open NDRs in the TMS at the last poll

    # Set only for a demo. Its data is deleted at this time.
    demo_until: Mapped[datetime | None] = mapped_column(Timestamp)

    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    last_polled_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_webhook_at: Mapped[datetime | None] = mapped_column(Timestamp)
