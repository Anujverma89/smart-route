"""Console sign-in. The TMS API key is the login, and decides which data is shown."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.core.console.models import ConsoleSession
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.ndr_poller_adapter import NDRPollerAdapter

COOKIE = "console_session"
SESSION_LENGTH = timedelta(hours=12)


async def is_valid_key(api_key: str, ndrs: NDRPollerAdapter) -> bool:
    """Ask the TMS, so that a key revoked there stops working here too."""
    try:
        await ndrs.get_page(api_key, per_page=1)
    except TMSError as exc:
        if exc.status_code in (401, 403):
            return False
        raise
    return True


async def create_session(
    db: AsyncSession, api_key: str, length: timedelta = SESSION_LENGTH
) -> str:
    """Return the token to keep in the browser's cookie."""
    now = datetime.now(timezone.utc)
    await db.execute(delete(ConsoleSession).where(ConsoleSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    db.add(
        ConsoleSession(
            token_hash=_hash(token),
            tms_api_key=api_key,
            expires_at=now + length,
        )
    )
    await db.commit()
    return token


async def end_session(db: AsyncSession, token: str) -> str | None:
    """Return the API key that was signed in."""
    api_key = await db.scalar(
        delete(ConsoleSession)
        .where(ConsoleSession.token_hash == _hash(token))
        .returning(ConsoleSession.tms_api_key)
    )
    await db.commit()
    return api_key


async def signed_in_key(
    token: str | None = Cookie(None, alias=COOKIE), db: AsyncSession = Depends(get_db)
) -> str:
    """Return the API key of the signed-in user, or respond with 401."""
    api_key = token and await db.scalar(
        select(ConsoleSession.tms_api_key).where(
            ConsoleSession.token_hash == _hash(token),
            ConsoleSession.expires_at > datetime.now(timezone.utc),
        )
    )
    if not api_key:
        raise HTTPException(401, "Sign in to continue")
    return api_key


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
