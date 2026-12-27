from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.db.session import get_db
from src.config.settings import get_settings
from src.core.auth.service import register_tenant
from src.core.integrations.auth_adapter import AuthAdapter, get_auth_adapter
from src.core.integrations.base_adapter import TMSError

settings = get_settings()

router = APIRouter(prefix="/auth", tags=["Authentication"])


class TenantResponse(BaseModel):
    """A registered tenant. The API key is left out on purpose."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    tenant_id: str


@router.post("/login")
async def login():
    return {"message": "Login endpoint"}


@router.post("/register", response_model=TenantResponse)
async def register(
    db: AsyncSession = Depends(get_db),
    auth_adapter: AuthAdapter = Depends(get_auth_adapter),
):
    try:
        return await register_tenant(settings.app_name, db, auth_adapter)
    except (TMSError, ValueError) as exc:
        raise HTTPException(502, "The TMS could not register the tenant") from exc
