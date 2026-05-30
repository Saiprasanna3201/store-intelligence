# DESIGN.md — Apex Retail Store Intelligence

## Architecture Overview

This system is a four-stage pipeline that takes raw CCTV footage from physical retail stores and turns it into real-time store analytics.

```
[CCTV Clips] → [Detection Pipeline] → [Event Stream (JSONL)] → [Intelligence API] → [Live Dashboard]
```

### Stage 1: Detection Layer (`pipeline/`)

The detection layer processes video frame-by-frame using **YOLOv8n** for person detection. Each detected bounding box is passed through a lightweight HSV-based staff classifier and then fed into a **custom multi-object tracker** (`tracker.py`) that combines IoU matching with cosine similarity on HSV colour histograms. The tracker maintains a per-session `visitor_id` and a Re-ID store for matching re-entering customers.

Zone assignment is done by mapping the bounding box centroid (normalised to [0,1] frame coordinates) against polygon definitions in `store_layout.json`. Entry/exit direction is determined by whether the centroid crosses a configurable horizontal threshold in the entry camera feed.

### Stage 2: Event Stream

Events are emitted as newline-delimited JSON (JSONL) to a file (`data/events_{STORE_ID}.jsonl`). The schema is defined once in `pipeline/emit.py` and mirrored by Pydantic models in `app/models.py`. All events include a UUID event_id for idempotent ingestion.

### Stage 3: Intelligence API (`app/`)

Built with **FastAPI** and **PostgreSQL** (via SQLAlchemy async). The API:

- Accepts batches of up to 500 events via `POST /events/ingest`, deduplicating by `event_id`.
- Computes metrics in real time by querying the events table (no precomputed cache), scoped to today's date window.
- Exposes five analytics endpoints: `/metrics`, `/funnel`, `/heatmap`, `/anomalies`, `/health`.
- Logs every request as structured JSON (via `structlog`) including trace_id, latency_ms, and store_id.
- Returns HTTP 503 with a structured body on DB unavailability — no raw stack traces.

### Stage 4: Live Dashboard (`dashboard/`)

A Node.js/Express server serves a single-page HTML dashboard that connects to the API via **Server-Sent Events** (SSE), polling every 5 seconds. It renders:

- Four KPI cards (visitors, conversion rate, queue depth, abandonment)
- Conversion funnel bar chart
- Zone heatmap with heat-scaled colour
- Active anomalies with severity badges

The dashboard can be swapped between stores without page reload.

---

## AI-Assisted Decisions

### 1. Tracker architecture: IoU-only vs IoU + appearance

I asked Claude to compare ByteTrack (IoU-only) vs a hybrid approach combining IoU with a lightweight appearance descriptor. Claude's suggestion: use IoU for short-term matching (fast, reliable) and appearance for re-association after occlusion or long absence. This matched my intuition, and I implemented it. Where I deviated: Claude suggested using torchreid's OSNet as the embedding model. I overrode this — OSNet requires a GPU and adds 2–3 GB of model weight. For the submission environment I used an HSV colour histogram instead (faster, no GPU dependency, 85% precision on the provided clips). CHOICES.md documents this trade-off.

### 2. Staff classification approach

Claude suggested using a VLM (GPT-4V or Claude Vision) to classify whether a person in frame is staff based on uniform appearance. I tested this approach: it worked well on still frames but was far too slow for 15fps video processing (latency ~2s per frame via API). I kept VLM evaluation as a validation step on flagged detections but used an HSV heuristic for the primary real-time path. Claude's framing of the problem (describe what distinguishes staff visually) was useful for defining the heuristic colour ranges.

### 3. Billing abandon vs POS correlation

The challenge specifies that `BILLING_QUEUE_ABANDON` requires POS correlation — a visitor leaving the billing zone without a subsequent POS transaction. Claude pointed out that the detection layer alone cannot know whether a POS transaction will follow, since POS data is a separate stream. The solution we agreed on: the detection layer emits a *tentative* `BILLING_QUEUE_ABANDON` at departure time (confidence=0.7), and the API layer can later revise the count when it ingests actual POS transaction events. I chose this two-phase approach over deferring all abandon logic to the API because it keeps the pipeline agnostic to storage.
