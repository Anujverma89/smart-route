"""Runs agent conversations and saves them."""

import copy
import logging
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import ColumnElement, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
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

logger = logging.getLogger(__name__)

DELIVERED_STATUS = "DELIVERED"
# NDRs made with the TMS's /v1/sandbox/ndr. They all have the same phone number.
SANDBOX_AWB_PREFIX = "DLVS"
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
    if shipment["opted_out"] or await _is_opted_out(db, awb, phone, api_key):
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
        **_ndr_columns(event, api_key), status=conversation.status, state={}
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


async def start_conversations(
    db: AsyncSession, api_key: str, events: list[dict[str, Any]]
) -> int:
    """Start a conversation for each new open NDR. Returns how many were started.

    Works in bulk, with the same few queries for one NDR or a hundred.
    """
    seen = set(
        await db.scalars(
            select(ConversationRecord.ndr_id).where(
                ConversationRecord.tms_api_key == api_key,
                ConversationRecord.ndr_id.in_([event["ndr_id"] for event in events]),
            )
        )
    )
    new = {event["ndr_id"]: event for event in events if event["ndr_id"] not in seen}
    if not new:
        return 0
    stopped = (
        await db.execute(
            select(ConversationRecord.awb, ConversationRecord.customer_phone).where(
                ConversationRecord.tms_api_key == api_key,
                ConversationRecord.status == "opted_out",
                ConversationRecord.customer_phone.in_(
                    [event["customer"]["phone"] for event in new.values()]
                ),
            )
        )
    ).all()
    opted_out = {_customer(awb, phone) for awb, phone in stopped}

    orchestrator = build_orchestrator(api_key)
    now = datetime.now(timezone.utc)
    rows, openings = [], {}
    for event in new.values():
        if _customer(event["awb"], event["customer"]["phone"]) in opted_out:
            continue
        try:
            conversation = Conversation.from_ndr(event)
            opening = orchestrator.start(conversation)
            row = _ndr_columns(event, api_key)
        except (KeyError, TypeError, ValueError) as exc:
            # One NDR we cannot read must not block the rest of its page.
            logger.error("NDR %s skipped: %s", event["ndr_id"], type(exc).__name__)
            continue
        openings[row["id"]] = opening
        rows.append(
            {
                **row,
                "status": conversation.status,
                "opt_out_synced": False,
                "state": _state(conversation),
                "waiting_since": now,
            }
        )
    if not rows:
        return 0

    # A shipment that already has a live conversation keeps it.
    started = list(
        await db.scalars(
            pg_insert(ConversationRecord)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=["awb"], index_where=text("status = 'active'")
            )
            .returning(ConversationRecord.id)
        )
    )
    if started:
        await db.execute(
            insert(EventRecord),
            [{"conversation_id": id_, "kind": "started"} for id_ in started],
        )
        await db.execute(
            insert(MessageRecord),
            [
                {
                    "conversation_id": id_,
                    "role": "assistant",
                    "channel": "chat",
                    "content": openings[id_],
                }
                for id_ in started
            ],
        )
    await db.commit()
    return len(started)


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

    for name in COLUMN_FIELDS:
        setattr(record, name, getattr(conversation, name))
    record.state = _state(conversation)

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


def _ndr_columns(event: dict[str, Any], api_key: str) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "awb": event["awb"],
        "ndr_id": event["ndr_id"],
        "brand": event["brand"],
        "reason_code": event["reason_code"],
        "attempted_at": datetime.fromisoformat(event["attempted_at"]),
        "customer_phone": event["customer"]["phone"],
        "tms_api_key": api_key,
    }


def _state(conversation: Conversation) -> dict[str, Any]:
    """The fields that have no column or table of their own."""
    state = asdict(conversation)
    for name in ("messages", *COLUMN_FIELDS):
        del state[name]
    return state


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


def _customer(awb: str, phone: str) -> str:
    """What STOP applies to: the phone number, or one shipment for a sandbox NDR.

    Otherwise one STOP in a test would block every later test NDR.
    """
    return awb if awb.startswith(SANDBOX_AWB_PREFIX) else phone


def _is_customer(awb: str, phone: str) -> ColumnElement[bool]:
    """The same rule as `_customer`, for a query."""
    if awb.startswith(SANDBOX_AWB_PREFIX):
        return ConversationRecord.awb == awb
    return ConversationRecord.customer_phone == phone


async def _opt_out_everywhere(db: AsyncSession, record: ConversationRecord) -> None:
    """STOP covers the customer, so close their other conversations too."""
    closed = await db.scalars(
        update(ConversationRecord)
        .where(
            _is_customer(record.awb, record.customer_phone),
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


async def _is_opted_out(
    db: AsyncSession, awb: str, phone: str, api_key: str
) -> bool:
    """Tenants are separate: each sandbox key has its own copy of the customers."""
    count = await db.scalar(
        select(func.count()).where(
            _is_customer(awb, phone),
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
