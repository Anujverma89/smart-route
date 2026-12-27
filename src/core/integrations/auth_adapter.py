import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter
from src.shared.constants import CREATE_TENANT


class AuthAdapter(BaseTMSAdapter):
    async def create_tenant(
        self, name: str, *, idempotency_key: str | None = None
    ) -> dict:
        """Register a tenant and get its API key. This call needs no API key."""
        return await self._post(CREATE_TENANT, None, {"name": name}, idempotency_key)


def get_auth_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> AuthAdapter:
    return AuthAdapter(client)
