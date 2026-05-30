from __future__ import annotations
from typing import Sequence
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, exists
from database import EventRecord
from models import StoreEvent, IngestResponse
import structlog

log = structlog.get_logger()


async def ingest_events(
    events: Sequence[StoreEvent], db: AsyncSession
) -> IngestResponse:
    accepted = 0
    rejected = 0
    duplicates = 0
    errors: list[dict] = []

    # Collect all event IDs to batch-check duplicates
    event_ids = [e.event_id for e in events]
    existing_ids: set[str] = set()

    if event_ids:
        result = await db.execute(
            select(EventRecord.event_id).where(EventRecord.event_id.in_(event_ids))
        )
        existing_ids = {row[0] for row in result.fetchall()}

    seen_in_batch: set[str] = set()

    for event in events:
        try:
            # Deduplication: already in DB or seen in this batch
            if event.event_id in existing_ids or event.event_id in seen_in_batch:
                duplicates += 1
                continue

            seen_in_batch.add(event.event_id)

            record = EventRecord(
                event_id=event.event_id,
                store_id=event.store_id,
                camera_id=event.camera_id,
                visitor_id=event.visitor_id,
                event_type=event.event_type,
                timestamp=event.timestamp,
                zone_id=event.zone_id,
                dwell_ms=event.dwell_ms,
                is_staff=event.is_staff,
                confidence=event.confidence,
                meta_queue_depth=event.metadata.queue_depth,
                meta_sku_zone=event.metadata.sku_zone,
                meta_session_seq=event.metadata.session_seq,
            )
            db.add(record)
            accepted += 1

        except Exception as exc:
            rejected += 1
            errors.append({"event_id": event.event_id, "error": str(exc)})
            log.error("event_ingest_error", event_id=event.event_id, error=str(exc))

    if accepted > 0:
        await db.commit()

    return IngestResponse(
        accepted=accepted,
        rejected=rejected,
        duplicates=duplicates,
        errors=errors,
    )
