from collections.abc import AsyncIterator
from typing import Literal

import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter
from src.shared.constants import GET_NDR

NDRStatus = Literal["open", "closed"]


class NDRPollerAdapter(BaseTMSAdapter):
    async def get_page(
        self,
        api_key: str,
        status: NDRStatus = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> dict:
        return await self._get(
            GET_NDR,
            api_key,
            params={"status": status, "page": page, "per_page": per_page},
        )

    async def iter_pages(
        self, api_key: str, status: NDRStatus = "open", per_page: int = 50
    ) -> AsyncIterator[dict]:
        """Yield each page of NDR events until `next_page` is null."""
        page = 1
        while page is not None:
            result = await self.get_page(api_key, status, page, per_page)
            yield result
            page = result["next_page"]

    async def get_by_awb(self, awb: str, api_key: str) -> dict:
        return await self._get(GET_NDR, api_key, params={"awb": awb})


def get_ndr_poller_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> NDRPollerAdapter:
    return NDRPollerAdapter(client)
