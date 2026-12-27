import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Depends, APIRouter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from src.config.db.session import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from src.core.auth.router import router as auth_router
from src.config.settings import get_settings
from tests.routers.conversation_router import router as test_router
from src.config.http_client import http_client
from src.core.console.router import STATIC_FILES, router as console_router
from src.core.conversations.call_router import router as call_router
from src.core.conversations.follow_up import run_follow_ups
from src.core.intake.router import router as intake_router
from src.core.intake.service import run_polling
from src.core.intake.demo import run_demo_cleanup

settings = get_settings()

app_router = APIRouter(prefix="/api", tags=["api"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Vercel stops the server between requests, which could freeze a worker while it
    # holds a database lock. There, open pages and the scheduler do this work instead.
    jobs = [] if settings.vercel else [run_follow_ups(), run_polling(), run_demo_cleanup()]
    workers = [asyncio.create_task(job) for job in jobs]
    yield
    for worker in workers:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
    await http_client.aclose()


app = FastAPI(lifespan=lifespan)


@app_router.get("/")
def read_root():
    return {"Forbidden"}


@app_router.get("/test-db")
async def test_db(
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(text("SELECT 1"))
    return {"status": "connected"}


if settings.env == "TEST":
    app_router.include_router(test_router)
    
    

app_router.include_router(auth_router)
app_router.include_router(call_router)
app_router.include_router(console_router)
app_router.include_router(intake_router)
app.include_router(app_router)


@app.get("/", include_in_schema=False)
def start_page():
    return FileResponse(STATIC_FILES / "start.html")


@app.get("/chat", include_in_schema=False)
def chat_page():
    return FileResponse(STATIC_FILES / "chat.html")


app.mount("/console", StaticFiles(directory=STATIC_FILES, html=True), name="console")
