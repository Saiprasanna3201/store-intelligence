"""
tracker.py — Multi-object tracker with Re-ID support.

Uses bounding-box IoU + appearance embedding similarity to maintain
visitor_id across frames and across brief occlusions.

Re-ID strategy:
  1. Within a clip: IoU + cosine similarity of HOG embedding.
  2. Cross-camera / re-entry: cosine similarity against an embedding
     store keyed by visitor_id, with a grace window of 120s.
"""

from __future__ import annotations
import uuid
import time
from dataclasses import dataclass, field
from typing import Optional
import numpy as np
from scipy.spatial.distance import cdist


REENTRY_GRACE_SECONDS = 120   # same person re-entering within 2 min → REENTRY event
IOU_THRESHOLD = 0.3
COSINE_THRESHOLD = 0.55       # lower = stricter match
MAX_MISSING_FRAMES = 30       # ~2s at 15fps before track is lost


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    """Compute IoU between two [x1,y1,x2,y2] boxes."""
    xa = max(a[0], b[0]); ya = max(a[1], b[1])
    xb = min(a[2], b[2]); yb = min(a[3], b[3])
    inter = max(0, xb - xa) * max(0, yb - ya)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _simple_embedding(frame: np.ndarray, box: np.ndarray) -> np.ndarray:
    """
    Lightweight appearance descriptor: 8x8 colour histogram in HSV.
    A full deployment would use an OSNet/torchreid model here.
    """
    x1, y1, x2, y2 = box.astype(int)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return np.zeros(192)
    import cv2
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist_h = np.histogram(hsv[:, :, 0], bins=64, range=(0, 180))[0]
    hist_s = np.histogram(hsv[:, :, 1], bins=64, range=(0, 256))[0]
    hist_v = np.histogram(hsv[:, :, 2], bins=64, range=(0, 256))[0]
    feat = np.concatenate([hist_h, hist_s, hist_v]).astype(float)
    norm = np.linalg.norm(feat)
    return feat / norm if norm > 0 else feat


@dataclass
class Track:
    track_id: int
    visitor_id: str
    box: np.ndarray                    # [x1,y1,x2,y2]
    embedding: np.ndarray
    last_seen_frame: int
    exit_frame: Optional[int] = None
    is_staff: bool = False
    entered: bool = False              # fired ENTRY event
    exited: bool = False               # fired EXIT event
    session_seq: int = 0
    zone_history: list[str] = field(default_factory=list)


class MultiTracker:
    def __init__(self):
        self._next_track_id = 0
        self._active: dict[int, Track] = {}
        self._lost: dict[int, Track] = {}   # track_id → track after disappearance
        # visitor_id → (embedding, last_exit_time) for re-entry matching
        self._reid_store: dict[str, tuple[np.ndarray, float]] = {}

    def _new_visitor_id(self) -> str:
        return "VIS_" + uuid.uuid4().hex[:6]

    def update(
        self,
        frame: np.ndarray,
        detections: list[dict],   # [{box, confidence, is_staff}]
        frame_idx: int,
        fps: float,
    ) -> list[Track]:
        """
        Match incoming detections to active tracks. Returns all active Track objects.
        """
        if not detections:
            self._age_tracks(frame_idx)
            return list(self._active.values())

        det_boxes = np.array([d["box"] for d in detections])
        det_embs = np.array([_simple_embedding(frame, d["box"]) for d in detections])

        active_ids = list(self._active.keys())
        if not active_ids:
            # No active tracks — create new ones
            for i, det in enumerate(detections):
                self._create_track(det, det_embs[i], frame_idx)
            return list(self._active.values())

        track_boxes = np.array([self._active[tid].box for tid in active_ids])
        track_embs = np.array([self._active[tid].embedding for tid in active_ids])

        # IoU cost matrix
        iou_matrix = np.zeros((len(active_ids), len(detections)))
        for i, tid in enumerate(active_ids):
            for j in range(len(detections)):
                iou_matrix[i, j] = _iou(track_boxes[i], det_boxes[j])

        # Cosine similarity
        if track_embs.shape[0] > 0 and det_embs.shape[0] > 0:
            cos_dist = cdist(track_embs, det_embs, metric="cosine")
            cos_sim = 1 - cos_dist
        else:
            cos_sim = iou_matrix.copy()

        score = 0.6 * iou_matrix + 0.4 * cos_sim

        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()

        # Greedy matching
        while True:
            idx = np.unravel_index(np.argmax(score), score.shape)
            ti, di = idx
            if score[ti, di] < IOU_THRESHOLD:
                break
            tid = active_ids[ti]
            self._active[tid].box = det_boxes[di]
            self._active[tid].embedding = det_embs[di]
            self._active[tid].last_seen_frame = frame_idx
            matched_tracks.add(ti)
            matched_dets.add(di)
            score[ti, :] = -1
            score[:, di] = -1

        # Unmatched detections → new tracks (or re-entries)
        for di, det in enumerate(detections):
            if di not in matched_dets:
                self._create_track(det, det_embs[di], frame_idx)

        # Age unmatched tracks
        for ti, tid in enumerate(active_ids):
            if ti not in matched_tracks:
                self._age_track(tid, frame_idx)

        return list(self._active.values())

    def _create_track(self, det: dict, emb: np.ndarray, frame_idx: int):
        # Check re-entry against reid store
        visitor_id = None
        now = time.time()
        for vid, (stored_emb, exit_time) in self._reid_store.items():
            if now - exit_time > REENTRY_GRACE_SECONDS:
                continue
            sim = 1 - float(cdist([emb], [stored_emb], metric="cosine")[0][0])
            if sim >= COSINE_THRESHOLD:
                visitor_id = vid
                break

        is_reentry = visitor_id is not None
        if visitor_id is None:
            visitor_id = self._new_visitor_id()

        tid = self._next_track_id
        self._next_track_id += 1
        track = Track(
            track_id=tid,
            visitor_id=visitor_id,
            box=det["box"],
            embedding=emb,
            last_seen_frame=frame_idx,
            is_staff=det.get("is_staff", False),
        )
        track._is_reentry = is_reentry  # type: ignore[attr-defined]
        self._active[tid] = track

    def _age_track(self, tid: int, frame_idx: int):
        track = self._active[tid]
        if frame_idx - track.last_seen_frame > MAX_MISSING_FRAMES:
            self._lost[tid] = track
            # Store embedding for re-entry detection
            self._reid_store[track.visitor_id] = (track.embedding, time.time())
            del self._active[tid]

    def _age_tracks(self, frame_idx: int):
        for tid in list(self._active.keys()):
            self._age_track(tid, frame_idx)

    def mark_exited(self, tid: int):
        if tid in self._active:
            track = self._active[tid]
            track.exited = True
            self._reid_store[track.visitor_id] = (track.embedding, time.time())
