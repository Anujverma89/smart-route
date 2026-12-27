import uuid
from collections.abc import Awaitable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.core.console import service
from src.core.console.sessions import (
    COOKIE,
    SESSION_LENGTH,
    create_session,
    end_session,
    is_valid_key,
    signed_in_key,
)
from src.core.intake.demo import end_demo
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.ndr_poller_adapter import (
    NDRPollerAdapter,
    get_ndr_poller_adapter,
)

STATIC_FILES = Path(__file__).parent / "static"

router = APIRouter(prefix="/console", tags=["console"])


class SignIn(BaseModel):
    api_key: SecretStr = Field(min_length=1, max_length=512)

    @field_validator("api_key")
    @classmethod
    def fits_in_a_header(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        if not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("The API key has characters that are not allowed")
        return value


class Reply(BaseModel):
    message: str = Field(min_length=1, max_length=4000, pattern=r"\S")


@router.post("/session", status_code=204)
async def sign_in(
    payload: SignIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    ndrs: NDRPollerAdapter = Depends(get_ndr_poller_adapter),
):
    api_key = payload.api_key.get_secret_value()
    try:
        valid = await is_valid_key(api_key, ndrs)
    except TMSError as exc:
        raise HTTPException(502, "The TMS is not responding. Try again soon.") from exc
    if not valid:
        raise HTTPException(401, "The TMS does not recognise this API key.")
    response.set_cookie(
        COOKIE,
        await create_session(db, api_key),
        max_age=int(SESSION_LENGTH.total_seconds()),
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.delete("/session", status_code=204)
async def sign_out(
    response: Response,
    token: str | None = Cookie(None, alias=COOKIE),
    db: AsyncSession = Depends(get_db),
):
    if token:
        api_key = await end_session(db, token)
        if api_key:
            await end_demo(db, api_key)  # does nothing unless it is a demo
    response.delete_cookie(COOKIE)


@router.get("/summary")
async def summary(
    api_key: str = Depends(signed_in_key), db: AsyncSession = Depends(get_db)
):
    return await service.get_summary(db, api_key)


@router.get("/conversations")
async def list_conversations(
    view: Literal["open", "desk", "agent", "resolved", "opted_out", "all"] = "desk",
    reason: str = "",
    search: str = "",
    offset: int = 0,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    return await service.list_conversations(
        db, api_key, view, reason, search.strip(), max(offset, 0)
    )


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    conversation = await service.get_conversation(db, api_key, conversation_id)
    if conversation is None:
        raise HTTPException(404, "Conversation not found")
    return conversation


@router.get("/shipments/{awb}/timeline")
async def get_timeline(
    awb: str, api_key: str = Depends(signed_in_key), db: AsyncSession = Depends(get_db)
):
    timeline = await service.get_timeline(db, api_key, awb)
    if not timeline:
        raise HTTPException(404, "Shipment not found")
    return timeline


@router.post("/conversations/{conversation_id}/take-over", status_code=204)
async def take_over(
    conversation_id: uuid.UUID,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    await _run(service.take_over(db, api_key, conversation_id))


@router.post("/conversations/{conversation_id}/give-back", status_code=204)
async def give_back(
    conversation_id: uuid.UUID,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    await _run(service.give_back(db, api_key, conversation_id))


@router.post("/conversations/{conversation_id}/messages", status_code=204)
async def send_reply(
    conversation_id: uuid.UUID,
    payload: Reply,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    await _run(service.send_reply(db, api_key, conversation_id, payload.message.strip()))


@router.post("/conversations/{conversation_id}/customer-messages", status_code=204)
async def receive_from_customer(
    conversation_id: uuid.UUID,
    payload: Reply,
    api_key: str = Depends(signed_in_key),
    db: AsyncSession = Depends(get_db),
):
    await _run(
        service.receive_from_customer(
            db, api_key, conversation_id, payload.message.strip()
        )
    )


async def _run(action: Awaitable[bool]) -> None:
    try:
        found = await action
    except service.NotAllowed as exc:
        raise HTTPException(409, str(exc)) from None
    if not found:
        raise HTTPException(404, "Conversation not found")
