#!/usr/bin/env bash
# run.sh — One command to process all clips for a store and feed events into the API.
# Usage: ./pipeline/run.sh /path/to/data STORE_BLR_002 [clip_start_utc]

set -euo pipefail

DATA_DIR="${1:-./data}"
STORE_ID="${2:-STORE_BLR_002}"
CLIP_START="${3:-2026-03-03T09:00:00Z}"
OUTPUT_FILE="./data/events_${STORE_ID}.jsonl"
API_URL="${API_URL:-http://localhost:8000}"

echo "▶ Running detection pipeline"
echo "  Store:      $STORE_ID"
echo "  Clips dir:  $DATA_DIR/clips"
echo "  Layout:     $DATA_DIR/store_layout.json"
echo "  Output:     $OUTPUT_FILE"
echo ""

python pipeline/detect.py \
  --clips "${DATA_DIR}/clips/${STORE_ID}" \
  --layout "${DATA_DIR}/store_layout.json" \
  --output "${OUTPUT_FILE}" \
  --store "${STORE_ID}" \
  --clip-start "${CLIP_START}"

echo ""
echo "▶ Ingesting events into API at ${API_URL}"
python pipeline/ingest_to_api.py --events "${OUTPUT_FILE}" --api-url "${API_URL}"

echo ""
echo "✓ Done. Check ${API_URL}/stores/${STORE_ID}/metrics"
