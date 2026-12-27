"""Chases customers who have not replied: one reminder, one call, then the desk."""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select

from src.config.db.session import AsyncSessionLocal
from src.core.conversations.calls import (
    OPEN_CALL_STATUSES,
    finish_unanswered,
    place_call,
)
from src.core.conversations.models import CallRecord, ConversationRecord
from src.core.conversations.service import (
    add_event,
    build_orchestrator,
    load,
    lock,
    save,
)
from src.core.intake.models import NDRFeed
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.shipment_adapter import IST
from src.core.integrations.voice_adapter import calls_enabled

logger = logging.getLogger(__name__)

REMIND_AFTER = timedelta(minutes=15)
CALL_AFTER = timedelta(minutes=30)
# Covers callbacks that never arrive and restarts during transcription.
CALL_TIMEOUT = timedelta(minutes=15)
CALL_HOURS = range(9, 21)  # IST
CHECK_EVERY_SECONDS = 60
# Per kind of job and check, so that a check ends before a serverless host stops it.
BATCH_SIZE = 10


async def run_follow_ups() -> None:
    """Check for due follow-ups every minute until cancelled."""
    while True:
        try:
            await follow_up_all()
        except Exception:
            logger.exception("Follow-up check failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


async def follow_up_all() -> None:
    now = datetime.now(timezone.utc)
    # Skip those that were reminded and are not due for the next step yet.
    due = or_(
        ConversationRecord.state["reminder_sent"].astext == "false",
        ConversationRecord.waiting_since <= now - CALL_AFTER,
    )
    if calls_enabled() and datetime.now(IST).hour not in CALL_HOURS:
        due = ConversationRecord.waiting_since > now - CALL_AFTER
    async with AsyncSessionLocal() as db:
        silent = await db.scalars(
            select(ConversationRecord.id).where(
                ConversationRecord.status == "active",
                ConversationRecord.waiting_since <= now - REMIND_AFTER,
                due,
            )
            # Newest first: a backlog must not delay the customers who can be rescued.
            .order_by(ConversationRecord.waiting_since.desc())
            .limit(BATCH_SIZE)
        )
        unsynced = await db.scalars(
            select(ConversationRecord.id).where(
                ConversationRecord.status == "opted_out",
                ConversationRecord.opt_out_synced.is_(False),
            )
            .order_by(func.random())  # one that keeps failing must not block others
            .limit(BATCH_SIZE)
        )
        stale_calls = await db.scalars(
            select(CallRecord.id).where(
                CallRecord.status.in_(OPEN_CALL_STATUSES),
                CallRecord.created_at <= now - CALL_TIMEOUT,
            )
        )
        jobs = [(_close_stale_call, call_id) for call_id in stale_calls]
        jobs += [(_sync_opt_out, id_) for id_ in unsynced]
        jobs += [(_follow_up, id_) for id_ in silent]

    for job, id_ in jobs:
        try:
            await job(id_)
        except Exception:  # one bad record must not stop the others
            logger.exception("Follow-up failed for %s", id_)


async def _follow_up(conversation_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as db:
        record = await lock(db, conversation_id, skip_locked=True)
        # The customer may have replied since the list was made.
        if record is None or record.status != "active" or not record.waiting_since:
            return
        waited = datetime.now(timezone.utc) - record.waiting_since
        if waited < REMIND_AFTER:
            return
        call_statuses = list(
            await db.scalars(
                select(CallRecord.status).where(
                    CallRecord.conversation_id == conversation_id
                )
            )
        )
        if any(status in OPEN_CALL_STATUSES for status in call_statuses):
            return

        conversation = await load(db, record)
        demo = await db.scalar(  # a visitor must not be able to make the app ring anyone
            select(NDRFeed.demo_until).where(NDRFeed.tms_api_key == record.tms_api_key)
        )
        if waited >= CALL_AFTER and calls_enabled() and not call_statuses and not demo:
            if datetime.now(IST).hour in CALL_HOURS:
                await place_call(db, record, conversation)
            return
        if waited < CALL_AFTER and conversation.reminder_sent:
            return

        # Sends the reminder, or hands over to the desk if it was already sent.
        saved_messages = len(conversation.messages)
        build_orchestrator(record.tms_api_key).handle_silence(conversation)
        await save(db, record, conversation, saved_messages, restart_wait=False)
        await db.commit()


async def _sync_opt_out(conversation_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as db:
        record = await lock(db, conversation_id, skip_locked=True)
        if record is None or record.opt_out_synced:
            return
        shipments = build_orchestrator(record.tms_api_key).tools.shipments
        try:
            await shipments.opt_out(
                record.awb,
                record.tms_api_key,
                idempotency_key=f"opt-out:{record.awb}",
            )
        except TMSError as exc:
            logger.error("Opt-out still not saved in TMS for %s: %s", record.awb, exc)
            return
        record.opt_out_synced = True
        add_event(db, record.id, "opt_out_saved")
        await db.commit()


async def _close_stale_call(call_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as db:
        await finish_unanswered(db, call_id, "no_answer")
