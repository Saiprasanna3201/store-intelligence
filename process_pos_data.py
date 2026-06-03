#!/usr/bin/env python3
"""
process_pos_data.py
-------------------
Correlates POS (Point-of-Sale) transaction data with foot-traffic events
from the Store Intelligence pipeline.

Usage:
    python process_pos_data.py \
        --pos data/pos_transactions.csv \
        --events data/events.json \
        --output data/conversion_analysis.json

Output JSON structure:
    {
      "summary": { "total_visitors": ..., "total_transactions": ..., "conversion_rate": ... },
      "hourly": [ { "hour": "2024-01-01T09:00", "visitors": 42, "transactions": 7, "conversion_rate": 0.167 } ],
      "zone_correlation": { "entrance": { "avg_visitors": ..., "avg_transactions": ... }, ... },
      "peak_analysis": { "peak_hour": ..., "peak_conversion_hour": ... }
    }
"""

import argparse
import json
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def load_pos_transactions(filepath: str) -> list[dict]:
    """Load POS CSV.  Expected columns (flexible):
      timestamp, transaction_id, amount, items, cashier_id
    """
    transactions = []
    path = Path(filepath)
    if not path.exists():
        print(f"[WARN] POS file not found: {filepath} — using empty dataset", file=sys.stderr)
        return transactions

    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Normalise timestamp key
            ts_key = next((k for k in row if "time" in k.lower() or "date" in k.lower()), None)
            if ts_key is None:
                continue
            try:
                ts = datetime.fromisoformat(row[ts_key].replace("Z", "+00:00"))
            except ValueError:
                continue
            transactions.append({
                "timestamp": ts,
                "transaction_id": row.get("transaction_id", row.get("id", "")),
                "amount": float(row.get("amount", row.get("total", 0)) or 0),
                "items": int(row.get("items", row.get("item_count", 1)) or 1),
            })

    print(f"[INFO] Loaded {len(transactions)} POS transactions from {filepath}")
    return transactions


def load_events(filepath: str) -> list[dict]:
    """Load foot-traffic events JSON produced by the YOLO/ByteTrack pipeline.
    Expected: list of { timestamp, event_type, zone, person_id, camera_id }
    """
    path = Path(filepath)
    if not path.exists():
        print(f"[WARN] Events file not found: {filepath} — using empty dataset", file=sys.stderr)
        return []

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    events = data if isinstance(data, list) else data.get("events", [])

    parsed = []
    for e in events:
        try:
            ts = datetime.fromisoformat(str(e.get("timestamp", "")).replace("Z", "+00:00"))
        except ValueError:
            continue
        parsed.append({
            "timestamp": ts,
            "event_type": e.get("event_type", "unknown"),
            "zone": e.get("zone", "unknown"),
            "person_id": e.get("person_id", e.get("track_id", -1)),
            "camera_id": e.get("camera_id", e.get("cam_id", "")),
        })

    print(f"[INFO] Loaded {len(parsed)} foot-traffic events from {filepath}")
    return parsed


# ---------------------------------------------------------------------------
# Core analysis
# ---------------------------------------------------------------------------

def bucket_to_hour(ts: datetime) -> str:
    return ts.replace(minute=0, second=0, microsecond=0).isoformat()


def count_unique_visitors_per_hour(events: list[dict]) -> dict[str, set]:
    """Count unique person_ids that appear in each hour bucket."""
    hourly: dict[str, set] = defaultdict(set)
    for e in events:
        if e["event_type"] in ("enter", "zone_entry", "detection"):
            hourly[bucket_to_hour(e["timestamp"])].add(e["person_id"])
    return hourly


def count_transactions_per_hour(transactions: list[dict]) -> dict[str, list]:
    hourly: dict[str, list] = defaultdict(list)
    for t in transactions:
        hourly[bucket_to_hour(t["timestamp"])].append(t)
    return hourly


def compute_zone_traffic(events: list[dict]) -> dict[str, dict]:
    """Per-zone visitor counts (unique visitors entering that zone)."""
    zone_visitors: dict[str, set] = defaultdict(set)
    for e in events:
        if e["event_type"] in ("zone_entry", "enter", "detection"):
            zone_visitors[e["zone"]].add(e["person_id"])
    return {zone: {"unique_visitors": len(ids)} for zone, ids in zone_visitors.items()}


def correlate(transactions: list[dict], events: list[dict]) -> dict:
    if not transactions and not events:
        return _empty_result()

    hourly_visitors = count_unique_visitors_per_hour(events)
    hourly_txns = count_transactions_per_hour(transactions)

    all_hours = sorted(set(list(hourly_visitors.keys()) + list(hourly_txns.keys())))

    hourly_rows = []
    for hour in all_hours:
        visitors = len(hourly_visitors.get(hour, set()))
        txns = hourly_txns.get(hour, [])
        n_txns = len(txns)
        revenue = sum(t["amount"] for t in txns)
        conversion = round(n_txns / visitors, 4) if visitors > 0 else 0.0
        hourly_rows.append({
            "hour": hour,
            "visitors": visitors,
            "transactions": n_txns,
            "revenue": round(revenue, 2),
            "conversion_rate": conversion,
            "avg_basket": round(revenue / n_txns, 2) if n_txns > 0 else 0.0,
        })

    total_visitors = sum(r["visitors"] for r in hourly_rows)
    total_txns = sum(r["transactions"] for r in hourly_rows)
    total_revenue = sum(r["revenue"] for r in hourly_rows)
    overall_conversion = round(total_txns / total_visitors, 4) if total_visitors > 0 else 0.0

    peak_row = max(hourly_rows, key=lambda r: r["visitors"], default=None)
    best_conv_row = max(hourly_rows, key=lambda r: r["conversion_rate"], default=None)

    zone_stats = compute_zone_traffic(events)

    return {
        "summary": {
            "total_visitors": total_visitors,
            "total_transactions": total_txns,
            "total_revenue": round(total_revenue, 2),
            "conversion_rate": overall_conversion,
            "avg_basket_size": round(total_revenue / total_txns, 2) if total_txns > 0 else 0.0,
        },
        "hourly": hourly_rows,
        "zone_traffic": zone_stats,
        "peak_analysis": {
            "peak_visitor_hour": peak_row["hour"] if peak_row else None,
            "peak_visitor_count": peak_row["visitors"] if peak_row else 0,
            "best_conversion_hour": best_conv_row["hour"] if best_conv_row else None,
            "best_conversion_rate": best_conv_row["conversion_rate"] if best_conv_row else 0.0,
        },
    }


def _empty_result() -> dict:
    return {
        "summary": {"total_visitors": 0, "total_transactions": 0, "total_revenue": 0,
                    "conversion_rate": 0, "avg_basket_size": 0},
        "hourly": [],
        "zone_traffic": {},
        "peak_analysis": {},
    }


# ---------------------------------------------------------------------------
# Demo / synthetic data generator
# ---------------------------------------------------------------------------

def generate_demo_data(out_dir: str = "data") -> None:
    """Generate realistic synthetic POS + events files for testing."""
    import random, os
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(42)

    base = datetime(2024, 3, 15, 8, 0, 0)
    zones = ["entrance", "electronics", "apparel", "checkout", "exit"]
    cameras = {"entrance": "CAM1", "electronics": "CAM2", "apparel": "CAM3", "checkout": "CAM5"}

    # ---- events.json ----
    events = []
    person_count = 0
    for hour_offset in range(10):  # 8 AM – 6 PM
        visitors_this_hour = rng.randint(20, 80)
        for _ in range(visitors_this_hour):
            person_count += 1
            pid = person_count
            t = base + timedelta(hours=hour_offset, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
            for zone in rng.sample(zones, k=rng.randint(2, len(zones))):
                events.append({
                    "timestamp": t.isoformat(),
                    "event_type": "zone_entry",
                    "zone": zone,
                    "person_id": pid,
                    "camera_id": cameras.get(zone, "CAM1"),
                })
                t += timedelta(seconds=rng.randint(30, 300))

    with open(f"{out_dir}/events.json", "w") as f:
        json.dump(events, f, indent=2)
    print(f"[DEMO] Wrote {len(events)} events → {out_dir}/events.json")

    # ---- pos_transactions.csv ----
    rows = []
    txn_id = 1000
    for hour_offset in range(10):
        n_txns = rng.randint(5, 25)
        for _ in range(n_txns):
            t = base + timedelta(hours=hour_offset, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
            rows.append({
                "timestamp": t.isoformat(),
                "transaction_id": f"TXN{txn_id}",
                "amount": round(rng.uniform(5, 250), 2),
                "items": rng.randint(1, 8),
            })
            txn_id += 1

    pos_path = f"{out_dir}/pos_transactions.csv"
    with open(pos_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["timestamp", "transaction_id", "amount", "items"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"[DEMO] Wrote {len(rows)} transactions → {pos_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Correlate POS data with foot-traffic events")
    parser.add_argument("--pos", default="data/pos_transactions.csv", help="Path to POS CSV")
    parser.add_argument("--events", default="data/events.json", help="Path to foot-traffic events JSON")
    parser.add_argument("--output", default="data/conversion_analysis.json", help="Output JSON path")
    parser.add_argument("--demo", action="store_true", help="Generate synthetic demo data and run analysis")
    args = parser.parse_args()

    if args.demo:
        print("[DEMO] Generating synthetic data...")
        generate_demo_data("data")

    transactions = load_pos_transactions(args.pos)
    events = load_events(args.events)

    result = correlate(transactions, events)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2)

    print(f"\n✅ Analysis complete → {args.output}")
    s = result["summary"]
    print(f"   Visitors:       {s['total_visitors']}")
    print(f"   Transactions:   {s['total_transactions']}")
    print(f"   Revenue:        ₹{s['total_revenue']:,.2f}")
    print(f"   Conversion:     {s['conversion_rate']*100:.1f}%")
    pa = result["peak_analysis"]
    if pa.get("peak_visitor_hour"):
        print(f"   Peak hour:      {pa['peak_visitor_hour']}  ({pa['peak_visitor_count']} visitors)")
        print(f"   Best conv hour: {pa['best_conversion_hour']}  ({pa['best_conversion_rate']*100:.1f}%)")


if __name__ == "__main__":
    main()
