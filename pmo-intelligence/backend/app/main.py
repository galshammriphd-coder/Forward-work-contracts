"""AI-Powered PMO Platform — application entry point."""
from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, api_crud, api_tenders, seed_tenders, config, models, seed
from .db import Base, SessionLocal, engine
from .services import automation, core


def upgrade_schema():
    """create_all() adds new tables but not new columns; add those here so an existing database keeps working."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    wanted = {"roles": [("modules", "JSON")], "risks": [("details", "JSON")]}
    with engine.begin() as con:
        for table, cols in wanted.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, kind in cols:
                if name not in have:
                    con.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}"))


def init_db():
    upgrade_schema()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed.seed_reference(db)
        db.commit()
        if config.SEED_DEMO:
            seed.seed_demo(db)
            seed_tenders.seed(db)


def _ticker(stop: threading.Event):
    """Background scheduler: scheduled automations, report schedules, daily risk snapshot."""
    while not stop.wait(60):
        try:
            with SessionLocal() as db:
                automation.run_scheduled(db)
                core.snapshot_risks(db)
                db.commit()
        except Exception as e:  # keep ticking; the failure is visible in the server log
            print(f"[scheduler] {type(e).__name__}: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.SECRET_KEY == config.DEV_SECRET:
        print("[security] PMO_SECRET_KEY is not set: using the development key. Set it before any real deployment.")
    init_db()
    stop = threading.Event()
    if config.SCHEDULER_ENABLED:
        threading.Thread(target=_ticker, args=(stop,), daemon=True).start()
    yield
    stop.set()


# FastAPI's built-in OpenTelemetry hook is switched off: the platform exports no telemetry, and the hook
# crashes every request when the installed opentelemetry-api is newer than the FastAPI release expects.
app = FastAPI(title="AI-Powered PMO Platform", version="1.0.0", lifespan=lifespan,
              telemetry={"tracing": False, "metrics": False, "logs": False})
app.include_router(api.router)
app.include_router(api_crud.router)
app.include_router(api_tenders.router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    t = time.perf_counter()
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - t) * 1000:.0f}"
    if request.url.path.startswith("/api"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    print(f"[error] {request.method} {request.url.path}: {type(exc).__name__}: {exc}")
    return JSONResponse({"detail": "Something went wrong on the server. The error was logged."}, status_code=500)


@app.get("/api/health")
def health():
    return {"status": "ok", "database": engine.url.get_backend_name()}


# Serve the built frontend (frontend/dist) when present, with SPA fallback.
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        # the page itself is never cached, so a browser always loads the version this server holds
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-store"})
