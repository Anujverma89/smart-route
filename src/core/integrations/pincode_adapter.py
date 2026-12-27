import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter, path_segment
from src.shared.constants import GET_PINCODE_SERVICEABILITY


class PincodeAdapter(BaseTMSAdapter):
    async def get_serviceability(self, pincode: str, api_key: str) -> dict:
        return await self._get(
            f"{GET_PINCODE_SERVICEABILITY}{path_segment(pincode)}", api_key
        )


def get_pincode_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> PincodeAdapter:
    return PincodeAdapter(client)
