"""FuelWise AI — FastAPI Application Entrypoint."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from .config import settings
from .database import Base, SessionLocal, engine
from .routers import auth, catalogue, fuel, journey, predict, trips, vehicles
from .seed import seed_database


def _ensure_sqlite_columns() -> None:
    """Safely migrate new columns onto existing local SQLite DBs."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    insp = inspect(engine)
    tables = insp.get_table_names()
    migrations = {
        "user_vehicles": [("is_default", "BOOLEAN NOT NULL DEFAULT 0")],
        "vehicle_models": [
            ("transmission", "VARCHAR(60)"),
            ("capacity_unit", "VARCHAR(20) NOT NULL DEFAULT 'litres'"),
            ("data_source", "VARCHAR(200) NOT NULL DEFAULT 'Official Manufacturer Specification'"),
            ("verification_status", "VARCHAR(40) NOT NULL DEFAULT 'verified'"),
        ],
    }
    with engine.begin() as conn:
        for tbl, cols in migrations.items():
            if tbl in tables:
                existing = {c["name"] for c in insp.get_columns(tbl)}
                for col_name, col_def in cols:
                    if col_name not in existing:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_def}"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns()
    report_path = Path(settings.ML_MODELS_DIR) / "evaluation_report.json"
    ml_report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    db = SessionLocal()
    try:
        seed_database(db, ml_report=ml_report)
    finally:
        db.close()
    yield


app = FastAPI(
    title="FuelWise AI API",
    description="Intelligent Fuel Prediction, Vehicle Health Monitoring & Smart Journey Optimization System",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(vehicles.router)
app.include_router(catalogue.router)
app.include_router(fuel.router)
app.include_router(predict.router)
app.include_router(journey.router)
app.include_router(trips.router)


@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "google_maps_mode": "live" if settings.google_maps_live_enabled else "development_mode",
    }
