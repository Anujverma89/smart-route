"""Follow-up calls: place one, store what the customer said, and act on it."""

import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import AsyncSessionLocal
from src.config.http_client import http_client
from src.core.agent.conversation import PHONE_NUMBER, Conversation
from src.core.agent.messages import DEFAULT_LANGUAGE, render
from src.core.conversations.models import CallRecord, ConversationRecord
from src.core.conversations.service import load, lock, reply_to, save
from src.core.integrations.voice_adapter import VOICES, VoiceAdapter, public_url
from src.core.voice.transcriber import transcribe

logger = logging.getLogger(__name__)

OPEN_CALL_STATUSES = ("placed", "transcribing")
UNANSWERED = {"no-answer", "busy", "failed", "canceled"}


async def place_call(
    db: AsyncSession, record: ConversationRecord, conversation: Conversation
) -> None:
    call = CallRecord(id=uuid.uuid4(), conversation_id=record.id)
    db.add(call)
    phone = record.customer_phone
    # Commit first, so Twilio's callback finds the call and nobody places another.
    await db.commit()

    # Hinglish has its own spoken text; the question is Hindi so the voice can read it.
    language = conversation.language
    if language not in VOICES:
        language = DEFAULT_LANGUAGE
    spoken = "hi" if language == "hinglish" else language
    text = render(
        "call",
        spoken,
        brand=conversation.brand,
        question=render(conversation.reason_code, spoken),
    )
    try:
        call.provider_call_id = await VoiceAdapter(http_client).call(
            phone, text, spoken, public_url(f"/api/calls/{call.id}/events")
        )
        await db.commit()
    except Exception as exc:
        # The type only: the message can contain the request.
        logger.error("Call %s could not be placed: %s", call.id, type(exc).__name__)
        await finish_unanswered(db, call.id, "failed")


async def claim_recording(db: AsyncSession, call_id: uuid.UUID) -> bool:
    """Mark a call as being transcribed. False if it was already handled."""
    claimed = await db.scalar(
        update(CallRecord)
        .where(CallRecord.id == call_id, CallRecord.status == "placed")
        .values(status="transcribing")
        .returning(CallRecord.id)
    )
    await db.commit()
    return claimed is not None


async def process_recording(
    call_id: uuid.UUID, recording_url: str, duration_seconds: int
) -> None:
    """Transcribe the answer, store it and pass it to the agent."""
    async with AsyncSessionLocal() as db:
        try:
            call = await db.get(CallRecord, call_id)
            record = await db.get(ConversationRecord, call.conversation_id)
            language = record.state["language"]
            await db.commit()  # do not hold a connection while transcribing

            audio = await VoiceAdapter(http_client).download_recording(recording_url)
            text, spoken_language = await transcribe(audio, language)
            if not text:
                await finish_unanswered(db, call_id, "no_answer")
                return

            record = await lock(db, call.conversation_id)
            await db.refresh(call)
            if call.status != "transcribing":  # timed out in the meantime
                await db.rollback()
                return
            call.status = "answered"
            call.duration_seconds = duration_seconds
            call.transcript = PHONE_NUMBER.sub("[phone number]", text)
            call.transcript_language = spoken_language
            # Saved on its own, so the transcript survives if the agent fails.
            await db.commit()

            record = await lock(db, call.conversation_id)
            await reply_to(db, record, text, channel="call")
            await db.commit()
        except Exception:
            logger.exception("Recording of call %s could not be processed", call_id)
            await db.rollback()
            await finish_unanswered(db, call_id, "failed")


async def finish_unanswered(db: AsyncSession, call_id: uuid.UUID, status: str) -> None:
    """Close a call that gave us no answer, and give the shipment to the desk."""
    call = await db.scalar(select(CallRecord).where(CallRecord.id == call_id))
    if call is None:
        return
    record = await lock(db, call.conversation_id)
    await db.refresh(call)
    if call.status in OPEN_CALL_STATUSES:
        call.status = status
    elif call.status != "answered":
        await db.commit()
        return
    # Leave it with the agent if the customer has written in the chat since the call.
    waiting = record.waiting_since
    if record.status == "active" and waiting and waiting <= call.created_at:
        conversation = await load(db, record)
        conversation.hand_off(f"Follow-up call: {status}")
        await save(db, record, conversation, len(conversation.messages))
    await db.commit()
