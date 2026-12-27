import logging
import secrets
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.config.settings import get_settings
from src.core.console.sessions import COOKIE, create_session, signed_in_key
from src.core.conversations.follow_up import follow_up_all
from src.core.intake import demo, service
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.sandbox_adapter import SandboxAdapter, get_sandbox_adapter

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "testserver"}

router = APIRouter(tags=["intake"])


class TestNDR(BaseModel):
    reason_code: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
    ]
    language: Literal["en", "hinglish", "hi", "ta"]


@router.get("/intake")
async def status(
    api_key: str = Depends(signed_in_key), db: AsyncSession = Depends(get_db)
):
    feed = await service.get_feed(db, api_key)
    return await service.describe_feed(db, feed) if feed else {"started": False}


@router.post("/intake")
async def start(
    request: Request,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    """The start of everything: register the webhook and begin the first poll."""
    feed = await service.start_feed(db, api_key, _public_base_url(request))
    return await service.describe_feed(db, feed)


@router.post("/demo")
async def start_demo(
    request: Request, response: Response, db: AsyncSession = Depends(get_db)
):
    """Sign the visitor in with a new, temporary key. The key is never shown."""
    try:
        api_key = await demo.start_demo(db, _public_base_url(request))
    except demo.DemosFull:
        raise HTTPException(503, "Many demos are running. Try again later.") from None
    except TMSError as exc:
        raise HTTPException(502, "The TMS is not responding. Try again soon.") from exc
    # No max_age, so the browser forgets it when it closes.
    response.set_cookie(
        COOKIE,
        await create_session(db, api_key, demo.DEMO_LENGTH),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return await service.describe_feed(db, await service.get_feed(db, api_key))


@router.post("/intake/poll")
async def poll(
    api_key: str = Depends(signed_in_key), db: AsyncSession = Depends(get_db)
):
    """Called by open pages, because a serverless host has no background worker."""
    feed = await service.get_feed(db, api_key)
    if feed is None:
        return {"started": False}
    feed_id = feed.id
    try:
        await service.poll_feed(db, feed_id)
    except TMSError as exc:
        raise HTTPException(502, "The TMS is not responding. Trying again.") from exc
    await follow_up_all()
    await demo.delete_expired_demos(db)
    feed = await service.get_feed(db, api_key)  # it may have been a demo that ended
    return await service.describe_feed(db, feed) if feed else {"started": False}


@router.post("/intake/test-ndr", status_code=201)
async def create_test_ndr(
    payload: TestNDR,
    api_key: str = Depends(signed_in_key),
    sandbox: SandboxAdapter = Depends(get_sandbox_adapter),
):
    """Create an NDR in the TMS only. It must come back by webhook or polling."""
    try:
        event = await sandbox.create_ndr(
            api_key,
            reason_code=payload.reason_code,
            language=payload.language,
            customer_name="Test Customer",
            # The same key on every retry, or a lost response creates two.
            idempotency_key=str(uuid.uuid4()),
        )
    except TMSError as exc:
        raise HTTPException(502, "The TMS is not responding. Try again soon.") from exc
    return {"awb": event["awb"]}


@router.get("/intake/tick", status_code=204)
async def tick(
    authorization: str = Header(""), db: AsyncSession = Depends(get_db)
):
    """For an outside scheduler, so work goes on when no page is open."""
    secret = get_settings().cron_secret
    if not secret or not secrets.compare_digest(
        authorization.encode(), f"Bearer {secret}".encode()
    ):
        raise HTTPException(404, "Not Found")
    await demo.delete_expired_demos(db)
    await service.poll_all()
    await follow_up_all()


@router.post("/webhooks/ndr/{token}", status_code=202)
async def ndr_created(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON") from None
    awb = _find_awb(payload)
    if awb is None:
        names = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
        logger.warning("Webhook without an AWB (%s). Polling will find it.", names)
    try:
        known = await service.receive_webhook(db, token, awb)
    except TMSError as exc:  # an error asks the sender to try again
        raise HTTPException(502, "The TMS is not responding") from exc
    if not known:
        raise HTTPException(404, "Not Found")
    return {"received": True}


def _find_awb(payload: Any) -> str | None:
    """The AWB may be at the top level or inside an object such as `data` or `ndr`."""
    if not isinstance(payload, dict):
        return None
    for source in (payload, *payload.values()):
        if isinstance(source, dict):
            awb = source.get("awb")
            if isinstance(awb, str) and 0 < len(awb) <= 64:
                return awb
    return None


def _public_base_url(request: Request) -> str | None:
    """Where the TMS can reach this app, or None when it runs on a laptop."""
    configured = get_settings().public_base_url
    if configured:
        return configured.rstrip("/")
    if request.url.hostname in LOCAL_HOSTS:
        return None
    return f"https://{request.url.netloc}"
