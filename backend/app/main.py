from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, audit, auth, chatbot, dashboard, documents, encryption, notifications, sharing
from app.config import get_settings
from app.database.session import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="Production API for AI-driven PII detection, permanent document redaction, AES-256-GCM encryption, and secure sharing.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(encryption.router)
    app.include_router(sharing.router)
    app.include_router(chatbot.router)
    app.include_router(dashboard.router)
    app.include_router(notifications.router)
    app.include_router(audit.router)
    app.include_router(admin.router)

    @app.get("/api/health")
    def health_check():
        return {"status": "healthy", "app": settings.APP_NAME}

    return app


app = create_app()
