import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.config.db.base import Base

Timestamp = DateTime(timezone=True)


class ConversationRecord(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # One live conversation per shipment, so two cannot change it at once.
        Index(
            "uq_conversations_active_awb",
            "awb",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    awb: Mapped[str] = mapped_column(String(64), index=True)
    ndr_id: Mapped[str] = mapped_column(String(64))
    brand: Mapped[str] = mapped_column(String(255))
    reason_code: Mapped[str] = mapped_column(String(64))
    attempted_at: Mapped[datetime] = mapped_column(Timestamp)
    # Neither of these may reach the model. Only the console shows the phone number.
    customer_phone: Mapped[str] = mapped_column(String(32), index=True)
    tms_api_key: Mapped[str] = mapped_column(String(512))

    status: Mapped[str] = mapped_column(String(20), index=True)
    handoff_reason: Mapped[str | None] = mapped_column(Text)
    opt_out_synced: Mapped[bool] = mapped_column(default=False)
    # The remaining fields of the agent's Conversation.
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    # When we last asked something that is still unanswered.
    waiting_since: Mapped[datetime | None] = mapped_column(Timestamp)


class MessageRecord(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))  # user or assistant
    channel: Mapped[str] = mapped_column(String(10))  # chat or call
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class EventRecord(Base):
    """A timeline entry that is not a message, a call or a change in the TMS."""

    __tablename__ = "shipment_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    # started, reminder_sent, handed_off, returned_to_agent, opted_out
    # or opt_out_saved
    kind: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class ResolutionRecord(Base):
    """One change written to the TMS."""

    __tablename__ = "ndr_resolutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(20))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class CallRecord(Base):
    __tablename__ = "customer_calls"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    # placed, transcribing, answered, no_answer or failed
    status: Mapped[str] = mapped_column(String(20), default="placed")
    provider_call_id: Mapped[str | None] = mapped_column(String(64))
    duration_seconds: Mapped[int | None]
    transcript: Mapped[str | None] = mapped_column(Text)
    transcript_language: Mapped[str | None] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
