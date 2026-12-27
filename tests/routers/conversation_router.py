import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.core.conversations.models import (
    CallRecord,
    ConversationRecord,
    MessageRecord,
    ResolutionRecord,
)
from src.core.conversations.report import build_report, resolution_status
from src.core.conversations.service import (
    CustomerOptedOut,
    NDRNotFound,
    handle_customer_message,
    start_conversation,
)
from src.core.integrations.base_adapter import TMSError

from ..schema.conversation_request_schema import (
    ConversationBaseSchema,
    CustomerMessageSchema,
)

router = APIRouter(prefix="/eval", tags=["evaluation api"])


@router.post("/conversations")
async def start(payload: ConversationBaseSchema, db: AsyncSession = Depends(get_db)):
    try:
        record, reply = await start_conversation(
            db, payload.awb, payload.tms_api_key.get_secret_value()
        )
    except CustomerOptedOut:
        raise HTTPException(409, "The customer has opted out of messages") from None
    except NDRNotFound:
        raise HTTPException(404, "This shipment has no NDR") from None
    except TMSError as exc:
        if exc.status_code in (401, 404):
            raise HTTPException(exc.status_code, str(exc)) from exc
        raise HTTPException(502, "The TMS is not available") from exc
    return {"conversation_id": record.id, "status": record.status, "reply": reply}


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: uuid.UUID,
    payload: CustomerMessageSchema,
    db: AsyncSession = Depends(get_db),
):
    """Handle a customer message. `reply` is null when nothing may be sent."""
    result = await handle_customer_message(db, conversation_id, payload.message)
    if result is None:
        raise HTTPException(404, "Conversation not found")
    record, reply = result
    return {"conversation_id": record.id, "status": record.status, "reply": reply}


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    record = await db.get(ConversationRecord, conversation_id)
    if record is None:
        raise HTTPException(404, "Conversation not found")

    async def rows(model, order_by):
        query = select(model).where(model.conversation_id == conversation_id)
        return list(await db.scalars(query.order_by(order_by)))

    changes = await rows(ResolutionRecord, ResolutionRecord.id)
    return {
        "conversation_id": record.id,
        "awb": record.awb,
        "ndr_id": record.ndr_id,
        "status": record.status,
        "resolution_status": resolution_status(
            record.status, {change.action for change in changes}
        ),
        "handoff_reason": record.handoff_reason,
        "messages": [
            {
                "role": message.role,
                "channel": message.channel,
                "content": message.content,
                "at": message.created_at,
            }
            for message in await rows(MessageRecord, MessageRecord.id)
        ],
        "calls": [
            {
                "status": call.status,
                "duration_seconds": call.duration_seconds,
                "transcript": call.transcript,
                "transcript_language": call.transcript_language,
                "at": call.created_at,
            }
            for call in await rows(CallRecord, CallRecord.created_at)
        ],
    }


@router.get("/reports/ndr-resolution")
async def ndr_resolution_report(
    start: date | None = None,
    end: date | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await build_report(db, start, end)
