from __future__ import annotations
import uuid
import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import OperationalError

from database import init_db, get_db
from models import (
    IngestRequest,
    IngestResponse,
    StoreMetrics,
    FunnelResponse,
    HeatmapResponse,
    AnomaliesResponse,
    HealthResponse,
)
from ingestion import ingest_events
from metrics import get_store_metrics
from funnel import get_store_funnel
from heatmap import get_store_heatmap
from anomalies import get_store_anomalies
from health import get_health

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    log.info("database_initialised")
    yield


app = FastAPI(title="Store Intelligence API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    trace_id = str(uuid.uuid4())
    store_id = request.path_params.get("store_id", "-")
    start = time.perf_counter()

    request.state.trace_id = trace_id

    try:
        response: Response = await call_next(request)
    except Exception as exc:
        log.error(
            "unhandled_exception",
            trace_id=trace_id,
            endpoint=str(request.url.path),
            error=str(exc),
        )
        raise

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    log.info(
        "request",
        trace_id=trace_id,
        store_id=store_id,
        endpoint=request.url.path,
        method=request.method,
        latency_ms=latency_ms,
        status_code=response.status_code,
    )
    response.headers["X-Trace-Id"] = trace_id
    return response


def db_error_response(exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"error": "database_unavailable", "detail": "Service temporarily unavailable."},
    )


# ── Routes ──────────────────────────────────────────────────────────────────


@app.post("/events/ingest", response_model=IngestResponse, status_code=200)
async def ingest(body: IngestRequest, db: AsyncSession = Depends(get_db)):
    try:
        result = await ingest_events(body.events, db)
        log.info("events_ingested", accepted=result.accepted, duplicates=result.duplicates)
        return result
    except OperationalError as exc:
        return db_error_response(exc)


@app.get("/stores/{store_id}/metrics", response_model=StoreMetrics)
async def metrics(store_id: str, db: AsyncSession = Depends(get_db)):
    try:
        return await get_store_metrics(store_id, db)
    except OperationalError as exc:
        return db_error_response(exc)


@app.get("/stores/{store_id}/funnel", response_model=FunnelResponse)
async def funnel(store_id: str, db: AsyncSession = Depends(get_db)):
    try:
        return await get_store_funnel(store_id, db)
    except OperationalError as exc:
        return db_error_response(exc)


@app.get("/stores/{store_id}/heatmap", response_model=HeatmapResponse)
async def heatmap(store_id: str, db: AsyncSession = Depends(get_db)):
    try:
        return await get_store_heatmap(store_id, db)
    except OperationalError as exc:
        return db_error_response(exc)


@app.get("/stores/{store_id}/anomalies", response_model=AnomaliesResponse)
async def anomalies(store_id: str, db: AsyncSession = Depends(get_db)):
    try:
        return await get_store_anomalies(store_id, db)
    except OperationalError as exc:
        return db_error_response(exc)


@app.get("/health", response_model=HealthResponse)
async def health(db: AsyncSession = Depends(get_db)):
    try:
        return await get_health(db)
    except OperationalError as exc:
        return db_error_response(exc)
