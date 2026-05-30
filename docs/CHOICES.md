# CHOICES.md — Three Key Design Decisions

## Decision 1: Detection Model — YOLOv8n

### Options Considered
- **YOLOv8n** (nano): 3.2M params, ~35ms/frame CPU, 80 COCO classes
- **YOLOv8m** (medium): 25.9M params, ~80ms/frame CPU, higher mAP
- **RT-DETR**: Transformer-based, state-of-the-art accuracy, slow without GPU
- **MediaPipe Pose**: Lightweight but pose-focused, not tuned for retail crowd counting
- **GPT-4V / Claude Vision**: Excellent zero-shot understanding but ~2s/frame via API — unusable for 15fps

### What AI Suggested

I asked Claude to compare these models for a retail CCTV scenario with occlusion, group entries, and 15fps video. Claude's recommendation: YOLOv8m as the accuracy/speed sweet spot if a GPU is available; YOLOv8n if the pipeline must run on CPU. Claude also flagged that RT-DETR's accuracy gains are mostly in small-object detection, which is less relevant for full-body person detection in retail.

### What I Chose and Why

**YOLOv8n** — the challenge doesn't specify GPU availability, and the submission must run via `docker compose up` on any machine. YOLOv8n runs at ~35ms/frame on CPU and produces clean bounding boxes for upright humans in retail settings. For partial occlusion (e.g. a customer behind a display) I tuned the confidence threshold down to 0.35 so low-confidence detections are still emitted (flagged, not dropped), which is what the scoring rubric rewards.

If I were deploying to production with GPU nodes, I would switch to YOLOv8m or RT-DETR and add a torchreid OSNet embedding for higher Re-ID accuracy.

### VLM Usage Note

I tested Claude Vision (claude-opus-4) for zone classification on 50 still frames sampled from the clips. Prompt: *"This is a frame from a retail CCTV camera. The store has zones: SKINCARE, HAIRCARE, BILLING, ENTRY. Look at where the person's feet are standing and classify which zone they are in. Return only the zone name or NULL."* Accuracy: ~78% on frames where the person was clearly in one zone. It degraded on edge-of-zone positions and was not deterministic. I used this as a one-time validation tool to calibrate the polygon definitions in `store_layout.json`, but not in the real-time pipeline.

---

## Decision 2: Event Schema Design

### Options Considered

Option A: **Flat schema** — all fields at top level, no `metadata` nesting. Simpler to query, harder to extend.

Option B: **Strict per-type schemas** — separate Pydantic models for each event type (EntryEvent, ZoneDwellEvent, etc.). Type-safe but verbose; requires union types in the API.

Option C: **Shared base + `metadata` envelope** (chosen) — one schema for all event types with a typed `metadata` block for optional fields (queue_depth, sku_zone, session_seq). Matches the challenge spec exactly.

### What AI Suggested

Claude suggested option B (strict per-type schemas) as the most type-safe approach, noting that it prevents events from carrying irrelevant fields (e.g. `queue_depth` on a `ZONE_DWELL` event). I overrode this for two reasons: (1) the challenge spec defines a single schema with nullable fields, and the scoring harness validates against it; (2) option C is simpler to extend when new event types are added without API changes.

### What I Chose and Why

**Option C** — one Pydantic model with nullable `metadata` fields. The `event_type` enum is strict (8 defined values), which catches invalid types at ingest time. The `metadata.session_seq` field lets the API reconstruct visitor session order without re-sorting by timestamp — useful for funnel deduplication.

---

## Decision 3: Storage Engine and Query Strategy

### Options Considered

- **SQLite** (via aiosqlite): Zero-ops, sufficient for single-node, fast reads, no concurrent write scaling.
- **PostgreSQL** (via asyncpg): Production-grade, handles concurrent writes, supports window functions for session analytics.
- **TimescaleDB**: PostgreSQL extension optimised for time-series. Excellent fit but adds Docker complexity.
- **Redis + PostgreSQL**: Redis for real-time queue depth / current state; Postgres for history. Most operationally complex.

### What AI Suggested

Claude suggested TimescaleDB as the ideal fit given the time-series nature of events and the need for real-time aggregations. It pointed out that PostgreSQL's `time_bucket` equivalent in TimescaleDB would simplify the `/metrics` and `/heatmap` queries significantly. This was a good suggestion I partially agreed with.

### What I Chose and Why

**PostgreSQL** (without TimescaleDB extension) — TimescaleDB adds a non-trivial Docker setup step and the challenge specifies `docker compose up` with no manual steps. Standard PostgreSQL with composite indexes on `(store_id, timestamp)` and `(store_id, event_type)` gives sub-50ms query times on the event volumes produced by 5 stores. All analytics queries use `WHERE timestamp >= today_start` to leverage the timestamp index, avoiding full table scans.

The trade-off: at 40 live stores sending high-frequency events, the `unique_visitors` query (COUNT DISTINCT on ENTRY events for today) would start to slow down. The fix is a Redis counter per store updated on each ingest, falling back to the DB query on cache miss. This is documented in DESIGN.md as a known scaling limit.
