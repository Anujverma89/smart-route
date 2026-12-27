import httpx
from src.config.settings import get_settings
from src.shared.constants import GET_NDR_BY_AWB
from fastapi import Depends
from src.config.http_client import get_http_client

settings = get_settings()


class NDRAdapter:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def get_ndr_report(self, awb: str, tms_api_key: str):
        url = f"{settings.base_api_uri}{GET_NDR_BY_AWB}awb={awb}"
        try:
            response = await self.client.get(
                url=url, headers={"Authorization": f"Bearer {tms_api_key}"}
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as exc:
            raise exc
        except httpx.RequestError as exc:
            raise exc


def get_ndr_adapter(client: httpx.AsyncClient = Depends(get_http_client)) -> NDRAdapter:
    return NDRAdapter(client=client)
