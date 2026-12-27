"""Brings NDRs in from the TMS, by polling and by webhook, and starts conversations.

Both routes end in `start_conversations`, which skips NDRs that were already handled,
so it does not matter if the same NDR arrives twice.
"""

import asyncio
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import AsyncSessionLocal
from src.config.http_client import http_client
from src.core.agent.tool_registry import OPEN_STATUS
from src.core.conversations.models import ConversationRecord
from src.core.conversations.service import SANDBOX_AWB_PREFIX, start_conversations
from src.core.intake.models import NDRFeed
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.ndr_poller_adapter import NDRPollerAdapter
from src.core.integrations.shipment_adapter import ShipmentAdapter
from src.core.integrations.webhook_adapter import WebhookAdapter

logger = logging.getLogger(__name__)

PER_PAGE = 50
# The least time between two polls of one feed, however many pages or servers ask.
FIRST_PASS_GAP = timedelta(seconds=3)
POLL_GAP = timedelta(seconds=45)
CHECK_EVERY_SECONDS = 5


async def start_feed(
    db: AsyncSession,
    api_key: str,
    base_url: str | None,
    *,
    demo_until: datetime | None = None,
) -> NDRFeed:
    """Create the feed for an API key and register its webhook. Safe to repeat."""
    await db.execute(
        insert(NDRFeed)
        .values(
            id=uuid.uuid4(),
            tms_api_key=api_key,
            webhook_token=secrets.token_urlsafe(32),
            next_page=1,
            caught_up=False,
            demo_until=demo_until,
        )
        .on_conflict_do_nothing(index_elements=["tms_api_key"])
    )
    await db.commit()
    feed = await get_feed(db, api_key)
    if base_url:
        url = f"{base_url}/api/webhooks/ndr/{feed.webhook_token}"
        try:
            await WebhookAdapter(http_client).register(url, api_key)
            feed.webhook_url = url
            await db.commit()
        except TMSError as exc:  # polling still finds every NDR
            logger.error("Webhook could not be registered: %s", exc)
    return feed


async def get_feed(db: AsyncSession, api_key: str) -> NDRFeed | None:
    return await db.scalar(select(NDRFeed).where(NDRFeed.tms_api_key == api_key))


async def describe_feed(db: AsyncSession, feed: NDRFeed) -> dict[str, Any]:
    await db.refresh(feed)
    conversations = await db.scalar(
        select(func.count()).where(ConversationRecord.tms_api_key == feed.tms_api_key)
    )
    return {
        "started": True,
        "demo_until": feed.demo_until,
        "caught_up": feed.caught_up,
        "open_ndrs": feed.total,
        "read": None if feed.caught_up else (feed.next_page - 1) * PER_PAGE,
        "conversations": conversations,
        "webhook_registered": feed.webhook_url is not None,
        "last_webhook_at": feed.last_webhook_at,
        "last_polled_at": feed.last_polled_at,
    }


async def poll_feed(db: AsyncSession, feed_id: uuid.UUID) -> int:
    """Read the next page of open NDRs. Returns how many conversations were started.

    The TMS adds new NDRs to the last page. After the first pass that page is read every
    time, plus one other page in turn, because pages shift when NDRs are resolved.
    """
    feed = await _claim_poll(db, feed_id)
    if feed is None:
        return 0
    if feed.demo_until:
        return await _poll_demo(db, feed)
    ndrs = NDRPollerAdapter(http_client)
    page, api_key, caught_up = feed.next_page, feed.tms_api_key, feed.caught_up

    result = await ndrs.get_page(api_key, page=page, per_page=PER_PAGE)
    events = result["data"]
    last_page = -(-result["total"] // PER_PAGE)
    if caught_up and last_page and page != last_page:
        newest = await ndrs.get_page(api_key, page=last_page, per_page=PER_PAGE)
        events = events + newest["data"]

    started = await start_conversations(db, api_key, events)
    await db.execute(
        update(NDRFeed)
        # Another poll may have read this page at the same time and moved on.
        .where(NDRFeed.id == feed_id, NDRFeed.next_page == page)
        .values(
            next_page=result["next_page"] or 1,
            caught_up=caught_up or result["next_page"] is None,
            total=result["total"],
        )
    )
    await db.commit()
    return started


async def _poll_demo(db: AsyncSession, feed: NDRFeed) -> int:
    """Read one page of NDRs, and after that only the ones the visitor creates."""
    ndrs = NDRPollerAdapter(http_client)
    api_key, first = feed.tms_api_key, not feed.caught_up
    # New NDRs go at the end, which is a new page when the last one is full.
    page = 1 if first else (feed.total or 0) // PER_PAGE + 1
    result = await ndrs.get_page(api_key, page=page, per_page=PER_PAGE)
    events = result["data"]
    if not first:
        events = [e for e in events if e["awb"].startswith(SANDBOX_AWB_PREFIX)]
    started = await start_conversations(db, api_key, events)
    await db.execute(
        update(NDRFeed)
        .where(NDRFeed.id == feed.id)
        .values(caught_up=True, total=result["total"])
    )
    await db.commit()
    return started


async def _claim_poll(db: AsyncSession, feed_id: uuid.UUID) -> NDRFeed | None:
    """Mark the feed as polled now, or return None if it was polled a moment ago."""
    now = datetime.now(timezone.utc)
    feed = await db.scalar(
        update(NDRFeed)
        .where(
            NDRFeed.id == feed_id,
            or_(
                NDRFeed.last_polled_at.is_(None),
                NDRFeed.last_polled_at < now - POLL_GAP,
                NDRFeed.caught_up.is_(False)
                & (NDRFeed.last_polled_at < now - FIRST_PASS_GAP),
            ),
        )
        .values(last_polled_at=now)
        .returning(NDRFeed)
        .execution_options(populate_existing=True)
    )
    await db.commit()
    return feed


async def receive_webhook(db: AsyncSession, token: str, awb: str | None) -> bool:
    """Handle an ndr.created event. Returns False if the token is unknown.

    Only the AWB is taken from the request. The NDR itself is read from the TMS.
    """
    feed = await db.scalar(
        update(NDRFeed)
        .where(NDRFeed.webhook_token == token)
        .values(last_webhook_at=datetime.now(timezone.utc))
        .returning(NDRFeed)
    )
    await db.commit()
    if feed is None:
        return False
    if awb is None:
        return True
    api_key = feed.tms_api_key
    shipment, ndrs = await asyncio.gather(
        ShipmentAdapter(http_client).get_shipment(awb, api_key),
        NDRPollerAdapter(http_client).get_by_awb(awb, api_key),
    )
    if shipment["status"] == OPEN_STATUS and not shipment["opted_out"]:
        await start_conversations(db, api_key, ndrs["data"][:1])
    return True


async def poll_all() -> None:
    async with AsyncSessionLocal() as db:
        feed_ids = list(await db.scalars(select(NDRFeed.id)))
        for feed_id in feed_ids:
            try:
                await poll_feed(db, feed_id)
            except Exception:  # one bad feed must not stop the others
                await db.rollback()
                logger.exception("Polling failed for feed %s", feed_id)


async def run_polling() -> None:
    """Poll every feed until cancelled. `_claim_poll` sets the actual pace."""
    while True:
        try:
            await poll_all()
        except Exception:
            logger.exception("Polling failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
