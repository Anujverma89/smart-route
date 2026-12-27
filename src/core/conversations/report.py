"""NDR resolution report."""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from src.core.conversations.models import (
    CallRecord,
    ConversationRecord,
    ResolutionRecord,
)
from src.core.integrations.shipment_adapter import IST

CONTACT_TARGET_MINUTES = 30
# In order: a shipment with several changes is reported under the first that applies.
RESOLUTION_BY_ACTION = {
    "return": "returned",
    "reattempt": "rescheduled",
    "address": "address_updated",
    "prepaid": "switched_to_prepaid",
}
RESOLUTION_BY_STATUS = {
    "active": "waiting_for_customer",
    "handed_off": "with_desk",
    "opted_out": "opted_out",
    "closed": "no_open_ndr",
}
RESCUED = {"rescheduled", "address_updated", "switched_to_prepaid"}


def resolution_status(conversation_status: str, actions: set[str]) -> str:
    for action, resolution in RESOLUTION_BY_ACTION.items():
        if action in actions:
            return resolution
    return RESOLUTION_BY_STATUS[conversation_status]


async def build_report(
    db: AsyncSession,
    start: date | None = None,
    end: date | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Summarise conversations started between two IST dates, both included.

    With an API key, only the conversations of that TMS tenant are counted.
    """
    query = (
        select(ConversationRecord)
        .options(defer(ConversationRecord.state))  # large, and not needed here
        .order_by(ConversationRecord.created_at)
    )
    if api_key:
        query = query.where(ConversationRecord.tms_api_key == api_key)
    if start:
        query = query.where(ConversationRecord.created_at >= _midnight(start))
    if end:
        next_day = _midnight(end + timedelta(days=1))
        query = query.where(ConversationRecord.created_at < next_day)
    records = list(await db.scalars(query))
    selected = query.with_only_columns(ConversationRecord.id).order_by(None)

    changes: dict[Any, list[ResolutionRecord]] = defaultdict(list)
    for change in await db.scalars(
        select(ResolutionRecord)
        .where(ResolutionRecord.conversation_id.in_(selected))
        .order_by(ResolutionRecord.id)
    ):
        changes[change.conversation_id].append(change)
    calls = {
        call.conversation_id: call
        for call in await db.scalars(
            select(CallRecord).where(CallRecord.conversation_id.in_(selected))
        )
    }

    rows = []
    for record in records:
        made = changes[record.id]
        call = calls.get(record.id)
        minutes = (
            _minutes(made[0].created_at - record.created_at) if made else None
        )
        rows.append(
            {
                "conversation_id": record.id,
                "ndr_id": record.ndr_id,
                "awb": record.awb,
                "brand": record.brand,
                "reason_code": record.reason_code,
                "resolution_status": resolution_status(
                    record.status, {change.action for change in made}
                ),
                "changes": [
                    {
                        "action": change.action,
                        "details": change.details,
                        "at": change.created_at,
                    }
                    for change in made
                ],
                "handoff_reason": record.handoff_reason,
                "minutes_to_contact": _minutes(
                    record.created_at - record.attempted_at
                ),
                "minutes_to_resolve": minutes,
                "call_status": call.status if call else None,
                "call_transcript": call.transcript if call else None,
            }
        )
    return {"summary": _summarise(rows), "ndrs": rows}


def _summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ndrs = [row for row in rows if row["resolution_status"] != "no_open_ndr"]
    rescued = [row for row in ndrs if row["resolution_status"] in RESCUED]
    resolve_times = [
        row["minutes_to_resolve"] for row in ndrs if row["minutes_to_resolve"] is not None
    ]
    in_time = [r for r in ndrs if r["minutes_to_contact"] <= CONTACT_TARGET_MINUTES]
    by_reason: dict[str, Counter] = defaultdict(Counter)
    for row in ndrs:
        by_reason[row["reason_code"]][row["resolution_status"]] += 1
    return {
        # Counts conversations started. Delivery to the customer is not tracked yet.
        "contacted": len(ndrs),
        "resolved": sum(bool(row["changes"]) for row in ndrs),
        "by_resolution_status": Counter(r["resolution_status"] for r in rows),
        "by_reason_code": by_reason,
        "rescued": len(rescued),
        "rescue_rate": _share(len(rescued), len(ndrs)),
        "contacted_within_30_minutes": _share(len(in_time), len(ndrs)),
        "median_minutes_to_resolve": median(resolve_times) if resolve_times else None,
        "calls": Counter(r["call_status"] for r in rows if r["call_status"]),
    }


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _minutes(duration: timedelta) -> float:
    return round(duration.total_seconds() / 60, 1)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=IST)
