#!/usr/bin/env python3
"""
ingest_to_api.py — Read a JSONL events file and POST batches to /events/ingest.

Usage:
    python pipeline/ingest_to_api.py --events data/events.jsonl --api-url http://localhost:8000
"""

from __future__ import annotations
import argparse
import json
import time
import sys
import httpx
from pathlib import Path

BATCH_SIZE = 200


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--realtime", action="store_true", help="Simulate realtime replay")
    args = parser.parse_args()

    events_path = Path(args.events)
    if not events_path.exists():
        print(f"Events file not found: {args.events}", file=sys.stderr)
        sys.exit(1)

    events = []
    with open(events_path) as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))

    print(f"Loaded {len(events)} events from {args.events}")

    total_accepted = 0
    total_rejected = 0
    total_dups = 0

    with httpx.Client(base_url=args.api_url, timeout=30) as client:
        for i in range(0, len(events), BATCH_SIZE):
            batch = events[i : i + BATCH_SIZE]
            payload = {"events": batch}

            if args.realtime:
                time.sleep(0.5)  # simulate realtime feed

            resp = client.post("/events/ingest", json=payload)
            if resp.status_code == 200:
                data = resp.json()
                total_accepted += data["accepted"]
                total_rejected += data["rejected"]
                total_dups += data["duplicates"]
                print(
                    f"  Batch {i//BATCH_SIZE + 1}: "
                    f"accepted={data['accepted']} rejected={data['rejected']} dups={data['duplicates']}"
                )
            else:
                print(f"  ERROR {resp.status_code}: {resp.text[:200]}", file=sys.stderr)

    print(f"\n✓ Total: accepted={total_accepted} rejected={total_rejected} duplicates={total_dups}")


if __name__ == "__main__":
    main()
