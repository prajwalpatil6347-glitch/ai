from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import admin, audit, auth, chatbot, dashboard, documents, encryption, notifications, sharing
from app.config import BASE_DIR, get_settings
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

    # Serve built React frontend when available (single-server production / cross-laptop mode)
    dist_dir = BASE_DIR / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(dist_dir.resolve())):
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
