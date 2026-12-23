from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import analytics, auth, calendar, data, forecasts, manuals, planning, profit, settings as settings_api
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.deps import seed_roles_and_settings
from app.models import entities  # noqa: F401


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure tables exist in local SQLite dev mode; production uses Alembic migrations.
    cfg = get_settings()
    if cfg.DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_roles_and_settings(db)
    finally:
        db.close()
    yield


cfg = get_settings()
app = FastAPI(
    title=cfg.APP_NAME,
    version="1.0.0",
    description="Single-Retailer Sales Forecasting & Intelligence Platform API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(data.router, prefix=API_PREFIX)
app.include_router(analytics.router, prefix=API_PREFIX)
app.include_router(forecasts.router, prefix=API_PREFIX)
app.include_router(calendar.router, prefix=API_PREFIX)
app.include_router(planning.router, prefix=API_PREFIX)
app.include_router(profit.router, prefix=API_PREFIX)
app.include_router(manuals.router, prefix=API_PREFIX)
app.include_router(settings_api.router, prefix=API_PREFIX)


@app.get("/health", tags=["Health"])
def health_check():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
        "app": cfg.APP_NAME,
    }
