import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter
from src.shared.constants import CREATE_SANDBOX_NDR


class SandboxAdapter(BaseTMSAdapter):
    async def create_ndr(
        self,
        api_key: str,
        *,
        reason_code: str,
        language: str,
        customer_name: str,
        idempotency_key: str | None = None,
    ) -> dict:
        """Create a fresh NDR for testing."""
        return await self._post(
            CREATE_SANDBOX_NDR,
            api_key,
            {
                "reason_code": reason_code,
                "language": language,
                "customer_name": customer_name,
            },
            idempotency_key,
        )


def get_sandbox_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> SandboxAdapter:
    return SandboxAdapter(client)
