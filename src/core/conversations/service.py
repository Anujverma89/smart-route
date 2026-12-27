"""Runs agent conversations and saves them."""

import copy
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.http_client import http_client
from src.core.agent.conversation import Conversation, PendingAction
from src.core.agent.messages import render
from src.core.agent.orchestrator import AgentOrchestrator
from src.core.agent.tool_registry import OPEN_STATUS, DeliveryTools
from src.core.conversations.models import (
    ConversationRecord,
    EventRecord,
    MessageRecord,
    ResolutionRecord,
)
from src.core.integrations.ndr_poller_adapter import NDRPollerAdapter
from src.core.integrations.pincode_adapter import PincodeAdapter
from src.core.integrations.shipment_adapter import ShipmentAdapter
from src.core.llm.client import choose_tool

DELIVERED_STATUS = "DELIVERED"
# Stored in their own columns or table instead of the state column.
COLUMN_FIELDS = ("status", "handoff_reason", "opt_out_synced")


class CustomerOptedOut(Exception):
    """The customer sent STOP, so no conversation may be started."""


class NDRNotFound(Exception):
    pass


def build_orchestrator(api_key: str) -> AgentOrchestrator:
    tools = DeliveryTools(
        ShipmentAdapter(http_client), PincodeAdapter(http_client), api_key
    )
    return AgentOrchestrator(choose_tool, tools)


async def start_conversation(
    db: AsyncSession, awb: str, api_key: str
) -> tuple[ConversationRecord, str]:
    """Start a conversation, or return the live one if this shipment has one."""
    live = await _find_live(db, awb)
    if live:
        return live

    shipment = await ShipmentAdapter(http_client).get_shipment(awb, api_key)
    events = (await NDRPollerAdapter(http_client).get_by_awb(awb, api_key))["data"]
    if not events:
        raise NDRNotFound(awb)
    event = events[0]
    phone = event["customer"]["phone"]
    if shipment["opted_out"] or await _is_opted_out(db, phone, api_key):
        raise CustomerOptedOut(awb)

    conversation = Conversation.from_ndr(event)
    if shipment["status"] == OPEN_STATUS:
        reply = build_orchestrator(api_key).start(conversation)
    else:
        conversation.status = "closed"
        delivered = shipment["status"] == DELIVERED_STATUS
        reply = render(
            "delivered" if delivered else "already_resolved",
            conversation.language,
            brand=conversation.brand,
        )
        conversation.add_reply(reply)

    record = ConversationRecord(
        id=uuid.uuid4(),
        awb=awb,
        ndr_id=event["ndr_id"],
        brand=event["brand"],
        reason_code=event["reason_code"],
        attempted_at=datetime.fromisoformat(event["attempted_at"]),
        customer_phone=phone,
        tms_api_key=api_key,
        status=conversation.status,
        state={},
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:  # another request started it first
        await db.rollback()
        live = await _find_live(db, awb)
        if live is None:
            raise
        return live
    add_event(db, record.id, "started")
    await save(db, record, conversation, saved_messages=0)
    await db.commit()
    return record, reply


async def handle_customer_message(
    db: AsyncSession, conversation_id: uuid.UUID, text: str
) -> tuple[ConversationRecord, str | None] | None:
    """Return the record and the reply to send, or None if there is no such id."""
    record = await lock(db, conversation_id)
    if record is None:
        return None
    reply = await reply_to(db, record, text)
    await db.commit()
    return record, reply


async def reply_to(
    db: AsyncSession, record: ConversationRecord, text: str, channel: str = "chat"
) -> str | None:
    conversation = await load(db, record)
    saved_messages = len(conversation.messages)
    if channel == "call":
        # A misheard "yes" must not book anything, so ask again in the chat.
        conversation.pending = None
    reply = await build_orchestrator(record.tms_api_key).handle_message(
        conversation, text
    )
    await save(db, record, conversation, saved_messages, channel)
    return reply


async def lock(
    db: AsyncSession, conversation_id: uuid.UUID, *, skip_locked: bool = False
) -> ConversationRecord | None:
    """Lock a conversation until commit, so its messages are handled in turn."""
    return await db.scalar(
        select(ConversationRecord)
        .where(ConversationRecord.id == conversation_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )


async def load(db: AsyncSession, record: ConversationRecord) -> Conversation:
    messages = await db.scalars(
        select(MessageRecord)
        .where(MessageRecord.conversation_id == record.id)
        .order_by(MessageRecord.id)
    )
    # A deep copy, or the agent's changes would also alter the record we compare with.
    state = copy.deepcopy(record.state)
    pending = state.pop("pending")
    return Conversation(
        **state,
        **{name: getattr(record, name) for name in COLUMN_FIELDS},
        pending=PendingAction(**pending) if pending else None,
        messages=[{"role": m.role, "content": m.content} for m in messages],
    )


async def save(
    db: AsyncSession,
    record: ConversationRecord,
    conversation: Conversation,
    saved_messages: int,
    channel: str = "chat",
    *,
    restart_wait: bool = True,
) -> None:
    """Save a conversation and what was added to it. The caller commits."""
    newly_opted_out = conversation.status == "opted_out" != record.status
    _add_events(db, record, conversation)
    saved_actions = len(record.state.get("completed_actions", []))

    state: dict[str, Any] = asdict(conversation)
    del state["messages"]
    for name in COLUMN_FIELDS:
        setattr(record, name, state.pop(name))
    record.state = state

    for message in conversation.messages[saved_messages:]:
        from_customer = message["role"] == "user"
        db.add(
            MessageRecord(
                conversation_id=record.id,
                role=message["role"],
                channel=channel if from_customer else "chat",
                content=message["content"],
            )
        )
        await db.flush()  # keeps ids in message order
    for action in conversation.completed_actions[saved_actions:]:
        db.add(
            ResolutionRecord(
                conversation_id=record.id,
                action=action["name"],
                details=action["arguments"],
            )
        )

    if conversation.status != "active" or conversation.completed_actions:
        record.waiting_since = None  # nothing left to chase
    elif restart_wait:
        record.waiting_since = datetime.now(timezone.utc)
    if newly_opted_out:
        await _opt_out_everywhere(db, record)


def add_event(
    db: AsyncSession, conversation_id: uuid.UUID, kind: str, detail: str | None = None
) -> None:
    db.add(EventRecord(conversation_id=conversation_id, kind=kind, detail=detail))


def _add_events(
    db: AsyncSession, record: ConversationRecord, conversation: Conversation
) -> None:
    """Compare with the saved record and note what has changed since."""
    if conversation.reminder_sent and not record.state.get("reminder_sent"):
        add_event(db, record.id, "reminder_sent")
    if conversation.status != record.status:
        if conversation.status == "handed_off":
            add_event(db, record.id, "handed_off", conversation.handoff_reason)
        elif conversation.status == "opted_out":
            add_event(db, record.id, "opted_out")
        elif conversation.status == "active":
            add_event(db, record.id, "returned_to_agent")
    if conversation.opt_out_synced and not record.opt_out_synced:
        add_event(db, record.id, "opt_out_saved")


async def _opt_out_everywhere(db: AsyncSession, record: ConversationRecord) -> None:
    """STOP covers the customer, so close their other conversations too."""
    closed = await db.scalars(
        update(ConversationRecord)
        .where(
            ConversationRecord.customer_phone == record.customer_phone,
            ConversationRecord.tms_api_key == record.tms_api_key,
            ConversationRecord.id != record.id,
            ConversationRecord.status != "opted_out",
        )
        .values(status="opted_out", waiting_since=None)
        .returning(ConversationRecord.id)
        .execution_options(synchronize_session=False)
    )
    for conversation_id in closed.all():
        add_event(db, conversation_id, "opted_out", "STOP sent about another shipment")


async def _is_opted_out(db: AsyncSession, phone: str, api_key: str) -> bool:
    """Tenants are separate: each sandbox key has its own copy of the customers."""
    count = await db.scalar(
        select(func.count()).where(
            ConversationRecord.customer_phone == phone,
            ConversationRecord.tms_api_key == api_key,
            ConversationRecord.status == "opted_out",
        )
    )
    return bool(count)


async def _find_live(
    db: AsyncSession, awb: str
) -> tuple[ConversationRecord, str] | None:
    record = await db.scalar(
        select(ConversationRecord).where(
            ConversationRecord.awb == awb, ConversationRecord.status == "active"
        )
    )
    if record is None:
        return None
    last_reply = await db.scalar(
        select(MessageRecord.content)
        .where(
            MessageRecord.conversation_id == record.id,
            MessageRecord.role == "assistant",
        )
        .order_by(MessageRecord.id.desc())
        .limit(1)
    )
    return record, last_reply
