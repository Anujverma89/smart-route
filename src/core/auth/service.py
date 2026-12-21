"""
Register a tenant using the API provided by the sandbox router.

The generated API key should be securely persisted in the database
for authentication in subsequent API requests.

Args:
    name: Tenant name to register.

Returns:
    Tenant registration details and persisted API key.

Raises:
    HTTPException: If tenant registration or database persistence fails.
"""

# app/services/delivery_tms.py

import httpx

from sqlalchemy.ext.asyncio import AsyncSession

from src.shared.constants import CREATE_TENANT
from .models import DeliveryTMSTenant
from src.config.settings import get_settings

setting = get_settings()


async def register_tenant(
    name: str,
    db: AsyncSession,
) -> DeliveryTMSTenant:

    url = f"{setting.base_api_uri}{CREATE_TENANT}"

    async with httpx.AsyncClient(timeout=15.0) as client:

        response = await client.post(
            url,
            json={"name": name},
        )

        response.raise_for_status()

        tenant_data = response.json()

    api_key = tenant_data.get("api_key")

    if not api_key:
        raise ValueError("Sandbox did not return an API key")

    tenant = DeliveryTMSTenant(
        name=name,
        api_key=api_key,
    )

    try:
        db.add(tenant)
        await db.commit()
        await db.refresh(tenant)

    except Exception:
        await db.rollback()
        raise

    return tenant
