from fastapi import FastAPI

from backend.config import configure_logging, settings
from backend.routes.chat import router as chat_router
from backend.routes.feedback import router as feedback_router
from backend.routes.health import router as health_router
from backend.routes.ingest import router as ingest_router

configure_logging()

app = FastAPI(title=settings.app.name, version=settings.app.version)

app.include_router(health_router)
app.include_router(chat_router)
app.include_router(feedback_router)
app.include_router(ingest_router)
