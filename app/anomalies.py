from __future__ import annotations
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, and_
from database import EventRecord
from models import AnomaliesResponse, Anomaly
from metrics import today_window


async def get_store_anomalies(store_id: str, db: AsyncSession) -> AnomaliesResponse:
    now = datetime.now(timezone.utc)
    start, end = today_window()
    anomalies: list[Anomaly] = []

    # --- 1. BILLING_QUEUE_SPIKE ---
    # Current queue depth from last BILLING_QUEUE_JOIN
    qd_result = await db.execute(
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
    latest_qd = qd_result.scalar()
    if latest_qd is not None:
        severity = "INFO"
        if latest_qd >= 10:
            severity = "CRITICAL"
        elif latest_qd >= 5:
            severity = "WARN"
        if latest_qd >= 5:
            anomalies.append(
                Anomaly(
                    anomaly_type="BILLING_QUEUE_SPIKE",
                    severity=severity,
                    description=f"Billing queue depth is {latest_qd}.",
                    suggested_action="Deploy additional staff to billing counters immediately.",
                    detected_at=now,
                    metadata={"queue_depth": latest_qd},
                )
            )

    # --- 2. CONVERSION_DROP vs 7-day avg ---
    week_ago = now - timedelta(days=7)
    # Today conversion rate
    uv_today_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= start,
                EventRecord.event_type == "ENTRY",
                EventRecord.is_staff == False,
            )
        )
    )
    uv_today: int = uv_today_r.scalar() or 0

    bq_today_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= start,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.is_staff == False,
            )
        )
    )
    ba_today_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= start,
                EventRecord.event_type == "BILLING_QUEUE_ABANDON",
                EventRecord.is_staff == False,
            )
        )
    )
    bq_today: int = bq_today_r.scalar() or 0
    ba_today: int = ba_today_r.scalar() or 0
    conv_today = (max(0, bq_today - ba_today) / uv_today) if uv_today > 0 else None

    # 7-day historical (excluding today)
    uv_hist_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= week_ago,
                EventRecord.timestamp < start,
                EventRecord.event_type == "ENTRY",
                EventRecord.is_staff == False,
            )
        )
    )
    uv_hist: int = uv_hist_r.scalar() or 0

    bq_hist_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= week_ago,
                EventRecord.timestamp < start,
                EventRecord.event_type == "BILLING_QUEUE_JOIN",
                EventRecord.is_staff == False,
            )
        )
    )
    ba_hist_r = await db.execute(
        select(func.count(distinct(EventRecord.visitor_id))).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= week_ago,
                EventRecord.timestamp < start,
                EventRecord.event_type == "BILLING_QUEUE_ABANDON",
                EventRecord.is_staff == False,
            )
        )
    )
    bq_hist: int = bq_hist_r.scalar() or 0
    ba_hist: int = ba_hist_r.scalar() or 0
    conv_hist = (max(0, bq_hist - ba_hist) / uv_hist) if uv_hist > 0 else None

    if conv_today is not None and conv_hist is not None and conv_hist > 0:
        drop_pct = (conv_hist - conv_today) / conv_hist * 100
        if drop_pct >= 20:
            severity = "CRITICAL" if drop_pct >= 40 else "WARN"
            anomalies.append(
                Anomaly(
                    anomaly_type="CONVERSION_DROP",
                    severity=severity,
                    description=f"Conversion rate dropped {drop_pct:.1f}% vs 7-day average.",
                    suggested_action="Review billing area staffing and product placement.",
                    detected_at=now,
                    metadata={
                        "today_rate": round(conv_today, 4),
                        "7day_avg_rate": round(conv_hist, 4),
                        "drop_pct": round(drop_pct, 2),
                    },
                )
            )

    # --- 3. DEAD_ZONE: no zone visits in last 30 minutes ---
    thirty_min_ago = now - timedelta(minutes=30)
    active_zones_r = await db.execute(
        select(distinct(EventRecord.zone_id)).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= thirty_min_ago,
                EventRecord.event_type.in_(["ZONE_ENTER", "ZONE_DWELL"]),
                EventRecord.zone_id != None,
                EventRecord.is_staff == False,
            )
        )
    )
    active_zones = {row[0] for row in active_zones_r.fetchall()}

    # All zones ever seen today
    all_zones_r = await db.execute(
        select(distinct(EventRecord.zone_id)).where(
            and_(
                EventRecord.store_id == store_id,
                EventRecord.timestamp >= start,
                EventRecord.zone_id != None,
            )
        )
    )
    all_zones = {row[0] for row in all_zones_r.fetchall()}
    dead_zones = all_zones - active_zones

    for zone in dead_zones:
        anomalies.append(
            Anomaly(
                anomaly_type="DEAD_ZONE",
                severity="INFO",
                description=f"Zone '{zone}' has had no customer visits in the last 30 minutes.",
                suggested_action="Check camera feed and consider staff walkthrough of the zone.",
                detected_at=now,
                metadata={"zone_id": zone},
            )
        )

    return AnomaliesResponse(store_id=store_id, anomalies=anomalies, checked_at=now)
