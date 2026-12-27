from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
    AsyncSession,
)

from src.config.settings import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.postgresql_uri,
    echo=False,
    pool_pre_ping=True,
    # Query values include phone numbers and messages, so keep them out of errors.
    hide_parameters=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
