"""HTTP app. The blocks own their routers; this file only mounts them."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import wiring

WEB = Path(__file__).resolve().parent.parent / "web"
WEB_DIST = WEB / "dist"
CRM_DIR = WEB / "crm"
FONT_DIR = WEB / "public" / "fonts"
# Paths of the screens in web/src/screens. Each gets index.html; any other unknown path stays 404.
SCREEN_PATHS = ("/pipeline", "/home", "/conversations", "/agent", "/deal", "/sign-in")
# The browser normalizes legacy links, preserving their query and fragment.
LEGACY_PATHS = ("/conversas", "/aprovacoes", "/ficha", "/painel", "/entrar")


def database_ready() -> bool:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return False
    try:
        with psycopg.connect(url, connect_timeout=2) as conn:
            conn.execute("SELECT 1 FROM jobs LIMIT 1")
    except psycopg.Error:
        return False
    return True


def create_app() -> FastAPI:
    app = FastAPI(title="llm-agent-crm", version="1.1.0")
    for module in wiring.ROUTERS:
        router = wiring.optional(module, "router")
        if router is not None:
            app.include_router(router)

    @app.get("/health")
    def health() -> JSONResponse:
        ready = database_ready()
        return JSONResponse(
            {"status": "ok" if ready else "not_ready", "fake_parts": wiring.fake_parts()},
            status_code=200 if ready else 503,
        )

    # Static replay and the local Inter files, before the app catch-all.
    if FONT_DIR.is_dir():
        app.mount("/fonts", StaticFiles(directory=FONT_DIR), name="fonts")
    if CRM_DIR.is_dir():
        app.mount("/crm", StaticFiles(directory=CRM_DIR, html=True), name="crm")

    # Last, so that the API routes win over the files.
    if WEB_DIST.is_dir():
        index = WEB_DIST / "index.html"

        def screen() -> FileResponse:
            return FileResponse(index)

        for path in (*SCREEN_PATHS, *LEGACY_PATHS):
            app.add_api_route(path, screen, methods=["GET"], include_in_schema=False)
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app


app = create_app()
