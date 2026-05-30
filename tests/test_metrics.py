# PROMPT: "Write integration tests for a FastAPI store analytics API. Test the
#   /metrics, /funnel, and /heatmap endpoints. Scenarios: all-staff clip (no
#   customer metrics), zero purchases (conversion 0), re-entry not double-counted
#   in funnel, heatmap normalisation 0-100. Use pytest-asyncio + httpx."
# CHANGES MADE:
#   - Added re-entry deduplication check in funnel test
#   - Replaced hardcoded timestamps with dynamic datetime.now()
#   - Added normalised_score range assertion for heatmap

import pytest
import uuid
from datetime import datetime, timezone
from httpx import AsyncClient


STORE_ID = "STORE_BLR_002"


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ev(event_type: str, visitor_id: str = None, zone_id: str = None,
        is_staff: bool = False, queue_depth: int = None, session_seq: int = 1) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": STORE_ID,
        "camera_id": "CAM_FLOOR_01",
        "visitor_id": visitor_id or ("VIS_" + uuid.uuid4().hex[:6]),
        "event_type": event_type,
        "timestamp": _ts(),
        "zone_id": zone_id,
        "dwell_ms": 45000 if event_type == "ZONE_DWELL" else 0,
        "is_staff": is_staff,
        "confidence": 0.9,
        "metadata": {"queue_depth": queue_depth, "sku_zone": zone_id, "session_seq": session_seq},
    }


@pytest.mark.asyncio
async def test_all_staff_clip_zero_visitors(client: AsyncClient):
    """All-staff clip: is_staff=True on all events → unique_visitors = 0."""
    events = [_ev("ENTRY", is_staff=True) for _ in range(5)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["unique_visitors"] == 0
    assert data["conversion_rate"] == 0.0


@pytest.mark.asyncio
async def test_zero_purchases_conversion_zero(client: AsyncClient):
    """Visitors enter but none reach billing → conversion = 0."""
    events = [_ev("ENTRY") for _ in range(10)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/metrics")
    assert resp.json()["conversion_rate"] == 0.0


@pytest.mark.asyncio
async def test_reentry_not_double_counted_in_funnel(client: AsyncClient):
    """
    Visitor exits and re-enters. Funnel should count them once at Entry stage.
    """
    vid = "VIS_reentrant"
    events = [
        _ev("ENTRY", visitor_id=vid, session_seq=1),
        _ev("EXIT", visitor_id=vid, session_seq=2),
        _ev("REENTRY", visitor_id=vid, session_seq=3),
    ]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/funnel")
    assert resp.status_code == 200
    stages = {s["stage"]: s["count"] for s in resp.json()["stages"]}
    # Entry stage should count 1 (ENTRY), not 2 (ENTRY + REENTRY)
    assert stages["Entry"] == 1


@pytest.mark.asyncio
async def test_heatmap_normalised_score_range(client: AsyncClient):
    """Normalised heatmap scores must be in [0, 100]."""
    events = [
        _ev("ZONE_DWELL", zone_id="SKINCARE", session_seq=1),
        _ev("ZONE_DWELL", zone_id="SKINCARE", session_seq=2),
        _ev("ZONE_DWELL", zone_id="HAIRCARE", session_seq=1),
        _ev("ZONE_ENTER", zone_id="SKINCARE", session_seq=3),
    ]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/heatmap")
    assert resp.status_code == 200
    for zone in resp.json()["zones"]:
        assert 0 <= zone["normalised_score"] <= 100


@pytest.mark.asyncio
async def test_funnel_drop_off_non_negative(client: AsyncClient):
    """Drop-off percentages must always be >= 0."""
    resp = await client.get(f"/stores/{STORE_ID}/funnel")
    for stage in resp.json()["stages"]:
        assert stage["drop_off_pct"] >= 0


@pytest.mark.asyncio
async def test_metrics_realtime_not_yesterday(client: AsyncClient):
    """Ingesting an event with yesterday's timestamp should not appear in today's metrics."""
    from datetime import timedelta
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    old_event = {
        "event_id": str(uuid.uuid4()),
        "store_id": STORE_ID,
        "camera_id": "CAM_ENTRY_01",
        "visitor_id": "VIS_old",
        "event_type": "ENTRY",
        "timestamp": yesterday,
        "zone_id": None, "dwell_ms": 0, "is_staff": False, "confidence": 0.9,
        "metadata": {"queue_depth": None, "sku_zone": None, "session_seq": 1},
    }
    await client.post("/events/ingest", json={"events": [old_event]})
    resp = await client.get(f"/stores/{STORE_ID}/metrics")
    assert resp.json()["unique_visitors"] == 0
