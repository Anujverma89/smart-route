"""Demo mode: a new TMS key with 50 chats, all deleted when the demo ends."""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import AsyncSessionLocal
from src.config.http_client import http_client
from src.core.console.models import ConsoleSession
from src.core.conversations.models import (
    CallRecord,
    ConversationRecord,
    EventRecord,
    MessageRecord,
    ResolutionRecord,
)
from src.core.intake.models import NDRFeed
from src.core.intake.service import poll_feed, start_feed
from src.core.integrations.auth_adapter import AuthAdapter

logger = logging.getLogger(__name__)

DEMO_LENGTH = timedelta(hours=1)
MAX_DEMOS = 50


class DemosFull(Exception):
    """Too many demos are running at once."""


async def start_demo(db: AsyncSession, base_url: str | None) -> str:
    """Create a TMS key, open its chats and return the key."""
    await delete_expired_demos(db)
    running = await db.scalar(
        select(func.count()).where(NDRFeed.demo_until.is_not(None))
    )
    if running >= MAX_DEMOS:
        raise DemosFull
    tenant = await AuthAdapter(http_client).create_tenant(
        "NDR Rescue demo", idempotency_key=str(uuid.uuid4())
    )
    api_key = tenant["api_key"]
    feed = await start_feed(
        db, api_key, base_url, demo_until=datetime.now(timezone.utc) + DEMO_LENGTH
    )
    try:
        await poll_feed(db, feed.id)
    except BaseException:
        await db.rollback()
        await end_demo(db, api_key)
        raise
    return api_key


async def end_demo(db: AsyncSession, api_key: str) -> None:
    """Delete everything saved for a demo key. Does nothing for a normal key."""
    # Locked first, so that nothing below can run for a key that is not a demo.
    feed = await db.scalar(
        select(NDRFeed)
        .where(NDRFeed.tms_api_key == api_key, NDRFeed.demo_until.is_not(None))
        .with_for_update()
    )
    if feed is None:
        await db.rollback()
        return
    # Wait for replies that are being saved, or they would refer to deleted rows.
    ids = list(
        await db.scalars(
            select(ConversationRecord.id)
            .where(ConversationRecord.tms_api_key == api_key)
            .with_for_update()
        )
    )
    for model in (MessageRecord, EventRecord, ResolutionRecord, CallRecord):
        await db.execute(delete(model).where(model.conversation_id.in_(ids)))
    await db.execute(delete(ConversationRecord).where(ConversationRecord.id.in_(ids)))
    await db.execute(delete(ConsoleSession).where(ConsoleSession.tms_api_key == api_key))
    await db.delete(feed)
    await db.commit()


async def delete_expired_demos(db: AsyncSession) -> None:
    expired = await db.scalars(
        select(NDRFeed.tms_api_key).where(
            NDRFeed.demo_until <= datetime.now(timezone.utc)
        )
    )
    for api_key in expired.all():
        await end_demo(db, api_key)


async def run_demo_cleanup() -> None:
    """Delete demos that have ended, every minute until cancelled."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await delete_expired_demos(db)
        except Exception:
            logger.exception("Demo cleanup failed")
        await asyncio.sleep(60)
