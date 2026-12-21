from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", case_sensitive=False, extra="ignore"
    )

    app_name: str | None
    debug: bool = False
    api_key: str | None = None
    base_api_uri: str | None
    postgresql_uri: str | None


@lru_cache(maxsize=1)
def get_settings():
    return Settings()
