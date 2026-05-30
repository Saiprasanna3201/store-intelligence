"""
emit.py — Constructs and serialises store events to JSONL.

Event schema matches the challenge specification exactly.
"""

from __future__ import annotations
import uuid
import json
from datetime import datetime, timezone, timedelta
from typing import Optional, IO


def _utc_ts(clip_start_utc: datetime, frame_idx: int, fps: float) -> str:
    offset = timedelta(seconds=frame_idx / fps)
    ts = clip_start_utc + offset
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_event(
    *,
    store_id: str,
    camera_id: str,
    visitor_id: str,
    event_type: str,
    clip_start: datetime,
    frame_idx: int,
    fps: float,
    zone_id: Optional[str] = None,
    dwell_ms: int = 0,
    is_staff: bool = False,
    confidence: float = 1.0,
    queue_depth: Optional[int] = None,
    sku_zone: Optional[str] = None,
    session_seq: int = 0,
) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": store_id,
        "camera_id": camera_id,
        "visitor_id": visitor_id,
        "event_type": event_type,
        "timestamp": _utc_ts(clip_start, frame_idx, fps),
        "zone_id": zone_id,
        "dwell_ms": dwell_ms,
        "is_staff": is_staff,
        "confidence": round(float(confidence), 4),
        "metadata": {
            "queue_depth": queue_depth,
            "sku_zone": sku_zone,
            "session_seq": session_seq,
        },
    }


class EventEmitter:
    def __init__(self, output_path: str):
        self._fh: IO = open(output_path, "a", encoding="utf-8")
        self._count = 0

    def emit(self, event: dict):
        self._fh.write(json.dumps(event) + "\n")
        self._fh.flush()
        self._count += 1

    @property
    def count(self) -> int:
        return self._count

    def close(self):
        self._fh.close()
