"""What the desk can see and do. Every query is limited to one TMS API key."""

import uuid
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import get_settings
from src.core.conversations.models import (
    CallRecord,
    ConversationRecord,
    MessageRecord,
    ResolutionRecord,
)
from src.core.conversations.report import build_report, resolution_status
from src.core.conversations.service import load, lock, save

PAGE_SIZE = 50

_has_changes = (
    func.jsonb_array_length(ConversationRecord.state["completed_actions"]) > 0
)
VIEWS = {
    "desk": ConversationRecord.status == "handed_off",
    "agent": and_(ConversationRecord.status == "active", ~_has_changes),
    "resolved": and_(ConversationRecord.status == "active", _has_changes),
    "opted_out": ConversationRecord.status == "opted_out",
    "all": ConversationRecord.id.is_not(None),
}


class NotAllowed(Exception):
    """The conversation's status does not allow this. The text is for the user."""


async def get_summary(db: AsyncSession, api_key: str) -> dict[str, Any]:
    summary = (await build_report(db, api_key=api_key))["summary"]
    return {
        **summary,
        "cost_per_rescue_inr": await _cost_per_rescue(db, api_key, summary["rescued"]),
    }


async def _cost_per_rescue(
    db: AsyncSession, api_key: str, rescued: int
) -> float | None:
    """Messages and calls only. The model runs on our own machine."""
    settings = get_settings()
    message_cost, call_cost = settings.cost_per_message_inr, settings.cost_per_call_inr
    if message_cost is None or call_cost is None or not rescued:
        return None
    messages = await db.scalar(
        select(func.count(MessageRecord.id))
        .join(ConversationRecord, ConversationRecord.id == MessageRecord.conversation_id)
        .where(
            ConversationRecord.tms_api_key == api_key, MessageRecord.role == "assistant"
        )
    )
    calls = await db.scalar(
        select(func.count(CallRecord.id))
        .join(ConversationRecord, ConversationRecord.id == CallRecord.conversation_id)
        .where(ConversationRecord.tms_api_key == api_key, CallRecord.status != "failed")
    )
    return round((messages * message_cost + calls * call_cost) / rescued, 2)


async def list_conversations(
    db: AsyncSession, api_key: str, view: str, search: str, offset: int
) -> dict[str, Any]:
    owned = ConversationRecord.tms_api_key == api_key
    counts = (
        await db.execute(
            select(
                *(func.count().filter(rule).label(name) for name, rule in VIEWS.items())
            ).where(owned)
        )
    ).one()

    query = select(ConversationRecord).where(owned, VIEWS[view])
    if search:
        query = query.where(
            or_(
                column.icontains(search, autoescape=True)
                for column in (
                    ConversationRecord.awb,
                    ConversationRecord.brand,
                    ConversationRecord.state["customer_name"].astext,
                )
            )
        )
    records = list(
        await db.scalars(
            query.order_by(ConversationRecord.created_at.desc(), ConversationRecord.id)
            .offset(offset)
            .limit(PAGE_SIZE + 1)
        )
    )
    return {
        "counts": counts._asdict(),
        "has_more": len(records) > PAGE_SIZE,
        "conversations": [_describe(record) for record in records[:PAGE_SIZE]],
    }


async def get_conversation(
    db: AsyncSession, api_key: str, conversation_id: uuid.UUID
) -> dict[str, Any] | None:
    record = await db.scalar(
        select(ConversationRecord).where(
            ConversationRecord.id == conversation_id,
            ConversationRecord.tms_api_key == api_key,
        )
    )
    if record is None:
        return None

    async def rows(model: Any, order_by: Any) -> list[Any]:
        query = select(model).where(model.conversation_id == conversation_id)
        return list(await db.scalars(query.order_by(order_by)))

    return {
        **_describe(record),
        "phone": record.customer_phone,
        "city": record.state["city"],
        "items": record.state["items"],
        "cod_amount": record.state["cod_amount"],
        "courier_remark": record.state["courier_remark"],
        "attempted_at": record.attempted_at,
        "messages": [
            {
                "role": message.role,
                "channel": message.channel,
                "content": message.content,
                "at": message.created_at,
            }
            for message in await rows(MessageRecord, MessageRecord.id)
        ],
        "changes": [
            {"action": change.action, "details": change.details, "at": change.created_at}
            for change in await rows(ResolutionRecord, ResolutionRecord.id)
        ],
        "calls": [
            {"status": call.status, "transcript": call.transcript, "at": call.created_at}
            for call in await rows(CallRecord, CallRecord.created_at)
        ],
    }


def _describe(record: ConversationRecord) -> dict[str, Any]:
    actions = {action["name"] for action in record.state["completed_actions"]}
    return {
        "id": record.id,
        "awb": record.awb,
        "brand": record.brand,
        "customer_name": record.state["customer_name"],
        "reason_code": record.reason_code,
        "status": record.status,
        "resolution_status": resolution_status(record.status, actions),
        "handoff_reason": record.handoff_reason,
        "created_at": record.created_at,
    }


async def take_over(db: AsyncSession, api_key: str, conversation_id: uuid.UUID) -> bool:
    """Stop the agent. Returns False if there is no such conversation."""
    record = await _lock_owned(db, api_key, conversation_id)
    if record is None:
        return False
    if record.status != "active":
        raise NotAllowed("The agent is not handling this conversation.")
    conversation = await load(db, record)
    conversation.hand_off("Taken over in the console")
    await save(db, record, conversation, len(conversation.messages))
    await db.commit()
    return True


async def give_back(db: AsyncSession, api_key: str, conversation_id: uuid.UUID) -> bool:
    """Let the agent answer again."""
    record = await _lock_owned(db, api_key, conversation_id)
    if record is None:
        return False
    if record.status != "handed_off":
        raise NotAllowed("The desk is not handling this conversation.")
    conversation = await load(db, record)
    conversation.status = "active"
    conversation.handoff_reason = None
    conversation.unclear_turns = 0
    try:
        await save(db, record, conversation, len(conversation.messages))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise NotAllowed(
            "The agent already has a newer conversation for this shipment."
        ) from None
    return True


async def send_reply(
    db: AsyncSession, api_key: str, conversation_id: uuid.UUID, text: str
) -> bool:
    record = await _lock_owned(db, api_key, conversation_id)
    if record is None:
        return False
    if record.status == "opted_out":
        raise NotAllowed("This customer sent STOP and must not be messaged.")
    if record.status != "handed_off":
        raise NotAllowed("Take over the conversation before replying.")
    db.add(
        MessageRecord(
            conversation_id=record.id, role="assistant", channel="desk", content=text
        )
    )
    await db.commit()
    return True


async def _lock_owned(
    db: AsyncSession, api_key: str, conversation_id: uuid.UUID
) -> ConversationRecord | None:
    record = await lock(db, conversation_id)
    return record if record and record.tms_api_key == api_key else None
