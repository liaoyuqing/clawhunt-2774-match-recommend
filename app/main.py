"""Application factory."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import match, metrics, mini
from app.config import Settings, load_settings
from app.db import build_engine, build_session_factory, ensure_schema
from app.errors import DomainError


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else load_settings()
    engine: Engine = build_engine(resolved)
    ensure_schema(engine, resolved.db_schema)
    factory: sessionmaker[Session] = build_session_factory(engine)

    app = FastAPI(
        title="Member space match recommendation service",
        version="0.1.0",
        description="Demand to supplier matching with a staff review gate before push.",
    )
    app.state.settings = resolved
    app.state.engine = engine
    app.state.session_factory = factory

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail()})

    @app.get("/health", tags=["ops"])
    def health() -> dict[str, str]:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
        return {"status": "ok", "schema": resolved.db_schema, "version": "0.1.0"}

    app.include_router(match.router)
    app.include_router(mini.router)
    app.include_router(metrics.router)
    return app
