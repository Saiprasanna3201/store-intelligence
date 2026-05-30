from __future__ import annotations
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct
from database import EventRecord
from models import HealthResponse, StoreHealth


STALE_THRESHOLD_SECONDS = 600  # 10 minutes


async def get_health(db: AsyncSession) -> HealthResponse:
    now = datetime.now(timezone.utc)

    # Get all stores and their last event timestamp
    result = await db.execute(
        select(EventRecord.store_id, func.max(EventRecord.timestamp))
        .group_by(EventRecord.store_id)
    )
    rows = result.fetchall()

    store_healths: list[StoreHealth] = []
    overall_degraded = False

    for store_id, last_ts in rows:
        if last_ts is None:
            store_healths.append(
                StoreHealth(
                    store_id=store_id,
                    status="NO_DATA",
                    last_event_timestamp=None,
                    lag_seconds=None,
                )
            )
            overall_degraded = True
            continue

        lag = (now - last_ts.replace(tzinfo=timezone.utc)).total_seconds()
        status = "STALE_FEED" if lag > STALE_THRESHOLD_SECONDS else "OK"
        if status != "OK":
            overall_degraded = True

        store_healths.append(
            StoreHealth(
                store_id=store_id,
                status=status,
                last_event_timestamp=last_ts,
                lag_seconds=round(lag, 1),
            )
        )

    service_status = "degraded" if overall_degraded else "healthy"
    if not store_healths:
        service_status = "healthy"  # No stores yet — not degraded

    return HealthResponse(
        service_status=service_status,
        stores=store_healths,
        checked_at=now,
    )
