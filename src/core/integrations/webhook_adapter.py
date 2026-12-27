import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter
from src.shared.constants import REGISTER_WEBHOOK


class WebhookAdapter(BaseTMSAdapter):
    async def register(
        self, url: str, api_key: str, *, idempotency_key: str | None = None
    ) -> dict:
        """Subscribe `url` to ndr.created events."""
        return await self._post(REGISTER_WEBHOOK, api_key, {"url": url}, idempotency_key)


def get_webhook_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> WebhookAdapter:
    return WebhookAdapter(client)
