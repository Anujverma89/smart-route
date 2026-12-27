"""Shared request handling for the Delivery TMS API: auth, retries and errors."""

import asyncio
import logging
import random
import re
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx

from src.core.integrations.rate_limiter import RateLimiter
from src.shared.constants import (
    MAX_REQUESTS_PER_MINUTE,
    RETRY_AFTER_STATUS_CODE,
    RETRYABLE_STATUS_CODES,
)

logger = logging.getLogger(__name__)

_limiter = RateLimiter(MAX_REQUESTS_PER_MINUTE)

MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 1.0
BACKOFF_MAX_SECONDS = 30.0
# The limit is per minute, so wait a full window if Retry-After is missing.
DEFAULT_RATE_LIMIT_WAIT_SECONDS = 60.0
# Give up instead of blocking the caller for longer than this.
MAX_RATE_LIMIT_WAIT_SECONDS = 120.0

RETRYABLE_EXCEPTIONS = (
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError,
)


class TMSError(Exception):
    """A TMS request failed, after retries where they apply.

    To try a failed write again, pass the same `idempotency_key` so that it
    cannot be applied twice.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        idempotency_key: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code  # None if no response was received
        self.code = code
        self.idempotency_key = idempotency_key


class BaseTMSAdapter:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def _get(
        self, path: str, api_key: str, params: dict[str, Any] | None = None
    ) -> dict:
        return await self._request("GET", path, api_key=api_key, params=params)

    async def _post(
        self,
        path: str,
        api_key: str | None,
        body: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> dict:
        # Chosen once per operation, so every retry sends the same key.
        return await self._request(
            "POST",
            path,
            api_key=api_key,
            body=body,
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        api_key: str | None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        name = f"{method} {_without_pincode(path)}"  # for logs and errors
        attempt = 1
        while True:
            await _limiter.wait(api_key or "")
            try:
                response = await self.client.request(
                    method, path, params=params, json=body, headers=headers
                )
            except RETRYABLE_EXCEPTIONS as exc:
                reason = type(exc).__name__
                delay = _backoff(attempt)
                if attempt >= MAX_ATTEMPTS:
                    raise TMSError(
                        f"{name} failed: {reason}",
                        idempotency_key=idempotency_key,
                    ) from exc
            else:
                if response.is_success:
                    return response.json() if response.content else {}

                reason = f"HTTP {response.status_code}"
                if response.status_code == RETRY_AFTER_STATUS_CODE:
                    delay = _rate_limit_wait(response)
                    retryable = delay <= MAX_RATE_LIMIT_WAIT_SECONDS
                else:
                    delay = _backoff(attempt)
                    retryable = response.status_code in RETRYABLE_STATUS_CODES

                if not retryable or attempt >= MAX_ATTEMPTS:
                    raise _error_from(response, name, idempotency_key)

            logger.warning(
                "%s: %s, attempt %d/%d, retrying in %.1fs",
                name,
                reason,
                attempt,
                MAX_ATTEMPTS,
                delay,
            )
            await asyncio.sleep(delay)
            attempt += 1


def path_segment(value: str) -> str:
    """Escape a value so it cannot change which endpoint is called."""
    value = value.strip()
    if value in ("", ".", ".."):
        raise ValueError(f"Invalid path value: {value!r}")
    return quote(value, safe="")


def _without_pincode(path: str) -> str:
    """A pincode is part of the customer's address, so keep it out of the logs."""
    return re.sub(r"(?<=/pincodes/)[^/]+", "[pincode]", path)


def _backoff(attempt: int) -> float:
    ceiling = min(BACKOFF_BASE_SECONDS * 2 ** (attempt - 1), BACKOFF_MAX_SECONDS)
    return random.uniform(ceiling / 2, ceiling)


def _rate_limit_wait(response: httpx.Response) -> float:
    """Read Retry-After, which is either seconds or an HTTP date."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isdecimal():
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
    except ValueError:
        return DEFAULT_RATE_LIMIT_WAIT_SECONDS
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def _error_from(
    response: httpx.Response, name: str, idempotency_key: str | None
) -> TMSError:
    """Build an error from the API's {"error": {"code", "message"}} body."""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        error = {}
    detail = error.get("message") or response.reason_phrase
    return TMSError(
        f"{name} returned {response.status_code}: {detail}",
        status_code=response.status_code,
        code=error.get("code"),
        idempotency_key=idempotency_key,
    )
