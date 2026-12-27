import httpx
from src.config.settings import get_settings

settings = get_settings()

# Created once at module import time
http_client = httpx.AsyncClient(
    base_url=settings.base_api_uri,
    timeout=5.0,
)

def get_http_client() -> httpx.AsyncClient:
    return http_client
