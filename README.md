# Apex Retail — Store Intelligence API

End-to-end pipeline: raw CCTV footage → live store analytics.

## Quick Start (5 commands)

```bash
git clone <your-repo-url> store-intelligence && cd store-intelligence

# 1. Start the API + database + dashboard
docker compose up -d

# 2. Install detection pipeline dependencies
pip install -r pipeline/requirements.txt

# 3. Run detection pipeline against your clips
bash pipeline/run.sh /path/to/data STORE_BLR_002 2026-03-03T09:00:00Z

# 4. Verify API is live
curl http://localhost:8000/stores/STORE_BLR_002/metrics

# 5. Open the live dashboard
open http://localhost:3000
```

## What's Running

| Service | URL | Description |
|---------|-----|-------------|
| Intelligence API | http://localhost:8000 | FastAPI REST API |
| Live Dashboard | http://localhost:3000 | Web UI with real-time metrics |
| PostgreSQL | localhost:5432 | Event storage |

## Running the Detection Pipeline

The pipeline processes CCTV clips from a single store and emits structured events to a JSONL file, then ingests them into the API.

**Expected data layout:**
```
/path/to/data/
├── clips/
│   └── STORE_BLR_002/
│       ├── cam_entry_01.mp4
│       ├── cam_floor_01.mp4
│       └── cam_billing_01.mp4
├── store_layout.json
└── pos_transactions.csv
```

**Run detection:**
```bash
# Process a single store
bash pipeline/run.sh /path/to/data STORE_BLR_002 2026-03-03T09:00:00Z

# Or run detection only (no API ingest):
python pipeline/detect.py \
  --clips /path/to/data/clips/STORE_BLR_002 \
  --layout /path/to/data/store_layout.json \
  --output /path/to/data/events_STORE_BLR_002.jsonl \
  --store STORE_BLR_002 \
  --clip-start 2026-03-03T09:00:00Z

# Then ingest separately:
python pipeline/ingest_to_api.py \
  --events /path/to/data/events_STORE_BLR_002.jsonl \
  --api-url http://localhost:8000

# Simulated real-time replay (for Part E dashboard):
python pipeline/ingest_to_api.py \
  --events /path/to/data/events_STORE_BLR_002.jsonl \
  --api-url http://localhost:8000 \
  --realtime
```

## API Endpoints

```
POST /events/ingest              Ingest up to 500 events (idempotent by event_id)
GET  /stores/{id}/metrics        Today's KPIs: visitors, conversion, dwell, queue
GET  /stores/{id}/funnel         Conversion funnel with drop-off %
GET  /stores/{id}/heatmap        Zone visit frequency + dwell, normalised 0-100
GET  /stores/{id}/anomalies      Active anomalies with severity and suggested action
GET  /health                     Service status + stale feed detection
```

## Running Tests

```bash
cd app
pip install -r requirements.txt
pip install aiosqlite pytest-asyncio pytest-cov

cd ..
pytest tests/ -v
```

Coverage target: >70% (enforced via `--cov-fail-under=70`).

## Project Structure

```
store-intelligence/
├── pipeline/
│   ├── detect.py          # YOLOv8 detection + tracking + event emission
│   ├── tracker.py         # Multi-object tracker with Re-ID
│   ├── emit.py            # Event schema + JSONL serialisation
│   ├── ingest_to_api.py   # Batch/realtime event → API ingestion
│   └── run.sh             # One-command pipeline runner
├── app/
│   ├── main.py            # FastAPI app + structured logging middleware
│   ├── models.py          # Pydantic event + response schemas
│   ├── database.py        # SQLAlchemy async setup + ORM models
│   ├── ingestion.py       # Deduplication + batch ingest
│   ├── metrics.py         # Real-time KPI computation
│   ├── funnel.py          # Session funnel with re-entry dedup
│   ├── heatmap.py         # Zone heatmap + normalisation
│   ├── anomalies.py       # Queue spike, conversion drop, dead zone
│   └── health.py          # Feed staleness detection
├── dashboard/
│   └── server.js          # Node.js SSE dashboard (http://localhost:3000)
├── tests/
│   ├── conftest.py        # Async fixtures with SQLite in-memory
│   ├── test_pipeline.py   # Schema, dedup, staff, re-entry, group tests
│   ├── test_metrics.py    # Metrics, funnel, heatmap edge cases
│   └── test_anomalies.py  # Anomaly detection correctness
└── docs/
    ├── DESIGN.md          # Architecture + AI-assisted decisions
    └── CHOICES.md         # Model, schema, storage decisions
```

## Architecture Notes

- **Detection**: YOLOv8n (CPU-compatible) + IoU/HSV-embedding tracker + polygon zone mapping
- **Staff classification**: HSV colour histogram heuristic (~85% precision, zero GPU overhead)
- **Re-ID**: Cosine similarity on HSV embeddings with 120s grace window for re-entry detection
- **Storage**: PostgreSQL with composite indexes on (store_id, timestamp)
- **All metrics**: Real-time DB queries scoped to today's window — not cached
- **Logging**: structlog JSON with trace_id, store_id, latency_ms on every request
- **Idempotency**: POST /events/ingest safe to call N times with same payload
- **Graceful degradation**: DB down → HTTP 503 with structured JSON body

## Live Dashboard

The dashboard at http://localhost:3000 connects via Server-Sent Events and updates every 5 seconds. It shows:
- Visitor count, conversion rate, queue depth, abandonment rate
- Conversion funnel bars
- Zone heatmap (heat-scaled colours)
- Active anomalies with severity and suggested actions

Switch between stores using the dropdown — no page reload required.
