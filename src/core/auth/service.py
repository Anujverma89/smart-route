from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth.models import DeliveryTMSTenant
from src.core.integrations.auth_adapter import AuthAdapter


async def register_tenant(
    name: str, db: AsyncSession, auth_adapter: AuthAdapter
) -> DeliveryTMSTenant:
    """Create a tenant in the TMS and save it with its API key.

    Raises:
        TMSError: If the TMS does not create the tenant.
        ValueError: If the TMS response has no API key.
    """
    tenant_data = await auth_adapter.create_tenant(name)
    api_key = tenant_data.get("api_key")
    if not api_key:
        raise ValueError("The TMS did not return an API key")

    tenant = DeliveryTMSTenant(
        name=name, api_key=api_key, tenant_id=tenant_data["tenant_id"]
    )
    db.add(tenant)
    await db.commit()
    return tenant
