from __future__ import annotations
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, and_, text
from database import EventRecord
from models import StoreMetrics, ZoneMetric


def today_window() -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now


async def get_store_metrics(store_id: str, db: AsyncSession) -> StoreMetrics:
    start, end = today_window()
    base = and_(
        EventRecord.store_id == store_id,
        EventRecord.timestamp >= start,
        EventRecord.timestamp <= end,
        EventRecord.is_staff == False,
    )

    # Unique visitors (by visitor_id on ENTRY events)
    uv_result = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(base, EventRecord.event_type == "ENTRY")
        )
    )
    unique_visitors: int = uv_result.scalar() or 0

    # Conversion: distinct visitors who were in billing zone 5 min before a POS tx
    # We approximate: visitors who had BILLING_QUEUE_JOIN and did NOT ABANDON
    join_result = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(base, EventRecord.event_type == "BILLING_QUEUE_JOIN")
        )
    )
    abandon_result = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(base, EventRecord.event_type == "BILLING_QUEUE_ABANDON")
        )
    )
    billing_joins: int = join_result.scalar() or 0
    billing_abandons: int = abandon_result.scalar() or 0
    converted = max(0, billing_joins - billing_abandons)
    conversion_rate = (converted / unique_visitors) if unique_visitors > 0 else 0.0

    # Avg dwell per zone
    zone_result = await db.execute(
        select(EventRecord.zone_id, func.avg(EventRecord.dwell_ms), func.count())
        .where(
            and_(
                base,
                EventRecord.event_type == "ZONE_DWELL",
                EventRecord.zone_id != None,
            )
        )
        .group_by(EventRecord.zone_id)
    )
    zone_metrics = [
        ZoneMetric(zone_id=row[0], avg_dwell_ms=float(row[1] or 0), visit_count=row[2])
        for row in zone_result.fetchall()
    ]

    # Current queue depth: latest BILLING_QUEUE_JOIN metadata
    queue_result = await db.execute(
        select(EventRecord.meta_queue_depth)
        .where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.timestamp >= start,
            )
        )
        .order_by(EventRecord.timestamp.desc())
        .limit(1)
    )
    queue_row = queue_result.scalar()
    queue_depth = queue_row if queue_row is not None else 0

    # Abandonment rate
    abandonment_rate = (billing_abandons / billing_joins) if billing_joins > 0 else 0.0

    return StoreMetrics(
        store_id=store_id,
        unique_visitors=unique_visitors,
        conversion_rate=round(conversion_rate, 4),
        avg_dwell_per_zone=zone_metrics,
        queue_depth=queue_depth,
        abandonment_rate=round(abandonment_rate, 4),
        window_start=start,
        window_end=end,
    )
