import httpx
from fastapi import Depends, Request
from src.shared.constants import GET_SHIPMENT
from src.config.settings import get_settings
from src.config.http_client import get_http_client

settings = get_settings()


class ShipmentAdapter:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def get_shipment(self, awb: str, api_key: str) -> dict:
        # base_url
        url = f"{settings.base_api_uri}{GET_SHIPMENT}{awb}"
        try:
            response = await self.client.get(
                url=url,
                headers={"Authorization": f"Bearer {api_key}"},
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as exc:
            raise exc
        except httpx.RequestError as exc:
            raise exc


def get_shipment_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> ShipmentAdapter:
    return ShipmentAdapter(client)
