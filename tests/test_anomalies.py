# PROMPT: "Write pytest tests for retail store anomaly detection. Test:
#   1. BILLING_QUEUE_SPIKE fires at queue_depth >= 5 with WARN, >= 10 with CRITICAL
#   2. DEAD_ZONE fires when a zone has had no visits in 30 minutes
#   3. No anomalies for empty store (shouldn't crash)
#   4. Anomaly schema has required fields: anomaly_type, severity, suggested_action
#   5. Severity enum is INFO | WARN | CRITICAL only"
# CHANGES MADE:
#   - Separated WARN vs CRITICAL threshold tests
#   - Added schema field assertions for every anomaly
#   - Used time-aware timestamps to simulate 31-min-old events for dead zone

import pytest
import uuid
from datetime import datetime, timezone, timedelta
from httpx import AsyncClient

STORE_ID = "STORE_BLR_002"
VALID_SEVERITIES = {"INFO", "WARN", "CRITICAL"}


def _ev(event_type: str, zone_id: str = None, queue_depth: int = None,
        timestamp: datetime = None, is_staff: bool = False) -> dict:
    ts = (timestamp or datetime.now(timezone.utc)).isoformat()
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": STORE_ID,
        "camera_id": "CAM_BILLING_01",
        "visitor_id": "VIS_" + uuid.uuid4().hex[:6],
        "event_type": event_type,
        "timestamp": ts,
        "zone_id": zone_id,
        "dwell_ms": 0,
        "is_staff": is_staff,
        "confidence": 0.88,
        "metadata": {"queue_depth": queue_depth, "sku_zone": zone_id, "session_seq": 1},
    }


@pytest.mark.asyncio
async def test_no_anomalies_empty_store(client: AsyncClient):
    resp = await client.get("/stores/STORE_EMPTY_ANOMALY/anomalies")
    assert resp.status_code == 200
    assert resp.json()["anomalies"] == []


@pytest.mark.asyncio
async def test_anomaly_schema_fields(client: AsyncClient):
    """Every anomaly must have required fields."""
    events = [_ev("BILLING_QUEUE_JOIN", zone_id="BILLING", queue_depth=7) for _ in range(3)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/anomalies")
    for anomaly in resp.json()["anomalies"]:
        assert "anomaly_type" in anomaly
        assert "severity" in anomaly
        assert "suggested_action" in anomaly
        assert "detected_at" in anomaly
        assert anomaly["severity"] in VALID_SEVERITIES


@pytest.mark.asyncio
async def test_billing_queue_warn_at_5(client: AsyncClient):
    events = [_ev("BILLING_QUEUE_JOIN", zone_id="BILLING", queue_depth=5)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/anomalies")
    spikes = [a for a in resp.json()["anomalies"] if a["anomaly_type"] == "BILLING_QUEUE_SPIKE"]
    assert len(spikes) > 0
    assert spikes[0]["severity"] == "WARN"


@pytest.mark.asyncio
async def test_billing_queue_critical_at_10(client: AsyncClient):
    events = [_ev("BILLING_QUEUE_JOIN", zone_id="BILLING", queue_depth=10)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/anomalies")
    spikes = [a for a in resp.json()["anomalies"] if a["anomaly_type"] == "BILLING_QUEUE_SPIKE"]
    assert any(s["severity"] == "CRITICAL" for s in spikes)


@pytest.mark.asyncio
async def test_dead_zone_detection(client: AsyncClient):
    """
    Zone visited 31 minutes ago → should trigger DEAD_ZONE anomaly.
    """
    old_ts = datetime.now(timezone.utc) - timedelta(minutes=31)
    events = [
        _ev("ZONE_ENTER", zone_id="SKINCARE", timestamp=old_ts),
        _ev("ZONE_ENTER", zone_id="HAIRCARE", timestamp=old_ts),
    ]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/anomalies")
    types = [a["anomaly_type"] for a in resp.json()["anomalies"]]
    assert "DEAD_ZONE" in types


@pytest.mark.asyncio
async def test_no_dead_zone_for_active_zone(client: AsyncClient):
    """Zone visited recently should NOT trigger DEAD_ZONE."""
    recent_ts = datetime.now(timezone.utc) - timedelta(minutes=5)
    events = [_ev("ZONE_ENTER", zone_id="MAKEUP", timestamp=recent_ts)]
    await client.post("/events/ingest", json={"events": events})
    resp = await client.get(f"/stores/{STORE_ID}/anomalies")
    dead = [a for a in resp.json()["anomalies"] if a["anomaly_type"] == "DEAD_ZONE"
            and a.get("metadata", {}).get("zone_id") == "MAKEUP"]
    assert len(dead) == 0
