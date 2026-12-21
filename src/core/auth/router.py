from fastapi import APIRouter, Depends
from .service import register_tenant
from src.config.settings import get_settings
from src.config.db.session import get_db

setting = get_settings()


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login")
async def login():
    return {"message": "Login endpoint"}


@router.post("/register")
async def register():
    key = await register_tenant(name=setting.app_name, db=Depends(get_db))
    return key
