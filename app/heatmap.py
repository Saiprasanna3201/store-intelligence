from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, and_
from database import EventRecord
from models import HeatmapResponse, HeatmapZone
from metrics import today_window


async def get_store_heatmap(store_id: str, db: AsyncSession) -> HeatmapResponse:
    start, end = today_window()
    base = and_(
        EventRecord.store_id == store_id,
        EventRecord.timestamp >= start,
        EventRecord.timestamp <= end,
        EventRecord.is_staff == False,
        EventRecord.zone_id != None,
    )

    # Session count for confidence flag
    session_result = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= start,
                EventRecord.event_type == "ENTRY",
                EventRecord.is_staff == False,
            )
        )
    )
    session_count: int = session_result.scalar() or 0
    data_confidence = session_count >= 20

    zone_result = await db.execute(
        select(
            EventRecord.zone_id,
            func.count(EventRecord.visitor_id).label("visit_freq"),
            func.avg(EventRecord.dwell_ms).label("avg_dwell"),
        )
        .where(and_(base, EventRecord.event_type.in_(["ZONE_ENTER", "ZONE_DWELL"])))
        .group_by(EventRecord.zone_id)
    )
    rows = zone_result.fetchall()

    if not rows:
        return HeatmapResponse(
            store_id=store_id,
            zones=[],
            data_confidence=data_confidence,
            generated_at=datetime.now(timezone.utc),
        )

    max_freq = max(r[1] for r in rows) or 1

    zones = [
        HeatmapZone(
            zone_id=row[0],
            visit_frequency=row[1],
            avg_dwell_ms=float(row[2] or 0),
            normalised_score=round((row[1] / max_freq) * 100, 2),
        )
        for row in rows
    ]

    return HeatmapResponse(
        store_id=store_id,
        zones=zones,
        data_confidence=data_confidence,
        generated_at=datetime.now(timezone.utc),
    )
