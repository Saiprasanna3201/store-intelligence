from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, and_
from database import EventRecord
from models import FunnelResponse, FunnelStage
from metrics import today_window


async def get_store_funnel(store_id: str, db: AsyncSession) -> FunnelResponse:
    start, end = today_window()
    base = and_(
        EventRecord.store_id == store_id,
        EventRecord.timestamp >= start,
        EventRecord.timestamp <= end,
        EventRecord.is_staff == False,
    )

    async def count_distinct_visitors(event_type: str) -> int:
        result = await db.execute(
            select(func.count(distinct(EventRecord.visitor_id))).where(
                and_(base, EventRecord.event_type == event_type)
            )
        )
        return result.scalar() or 0

    # Count distinct visitor sessions per funnel stage
    # Re-entries: visitor who has REENTRY should count once (via ENTRY dedup)
    entry_count = await count_distinct_visitors("ENTRY")
    zone_visit_count: int = (
        await db.execute(
            select(func.count(distinct(EventRecord.visitor_id))).where(
                and_(base, EventRecord.event_type.in_(["ZONE_ENTER", "ZONE_DWELL"]))
            )
        )
    ).scalar() or 0

    billing_count = await count_distinct_visitors("BILLING_QUEUE_JOIN")
    # Purchase = billing join minus abandon
    abandon_count = await count_distinct_visitors("BILLING_QUEUE_ABANDON")
    purchase_count = max(0, billing_count - abandon_count)

    def drop_off(current: int, previous: int) -> float:
        if previous == 0:
            return 0.0
        return round((1 - current / previous) * 100, 2)

    stages = [
        FunnelStage(stage="Entry", count=entry_count, drop_off_pct=0.0),
        FunnelStage(
            stage="Zone Visit",
            count=zone_visit_count,
            drop_off_pct=drop_off(zone_visit_count, entry_count),
        ),
        FunnelStage(
            stage="Billing Queue",
            count=billing_count,
            drop_off_pct=drop_off(billing_count, zone_visit_count),
        ),
        FunnelStage(
            stage="Purchase",
            count=purchase_count,
            drop_off_pct=drop_off(purchase_count, billing_count),
        ),
    ]

    return FunnelResponse(store_id=store_id, stages=stages, window_start=start, window_end=end)
