import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.core.conversations.calls import (
    UNANSWERED,
    claim_recording,
    finish_unanswered,
    process_recording,
)
from src.core.integrations.voice_adapter import (
    HANG_UP,
    calls_enabled,
    is_from_twilio,
    public_url,
)

router = APIRouter(prefix="/calls", tags=["calls"])


@router.post("/{call_id}/events")
async def receive_call_event(
    call_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Twilio reports call and recording progress here."""
    form = {name: str(value) for name, value in (await request.form()).items()}
    signature = request.headers.get("X-Twilio-Signature", "")
    url = public_url(request.url.path) if calls_enabled() else ""
    if not url or not is_from_twilio(url, form, signature):
        raise HTTPException(403, "Invalid signature")

    # Only this event means the recording is ready to download.
    if form.get("RecordingStatus") == "completed":
        if await claim_recording(db, call_id):
            background.add_task(
                process_recording,
                call_id,
                form["RecordingUrl"],
                int(form.get("RecordingDuration") or 0),
            )
    elif form.get("CallStatus") in UNANSWERED:
        status = "failed" if form["CallStatus"] == "failed" else "no_answer"
        await finish_unanswered(db, call_id, status)
    return Response(HANG_UP, media_type="application/xml")
