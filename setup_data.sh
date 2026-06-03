#!/usr/bin/env bash
# =============================================================================
# setup_data.sh — One-script data preparation for Store Intelligence pipeline
# =============================================================================
# Usage:
#   chmod +x setup_data.sh
#   ./setup_data.sh                          # interactive, detects uploaded files
#   ./setup_data.sh --demo                   # generate synthetic demo data
#   ./setup_data.sh --video path/to/vid.mp4  # point at a specific video file
#
# What it does:
#   1. Creates the expected data/ directory structure
#   2. Detects any uploaded competition files and moves them to the right places
#   3. Validates that required dependencies (Python, ffmpeg, PostgreSQL) are present
#   4. Optionally generates synthetic demo data for testing
#   5. Prints a ready-to-run command summary
# =============================================================================

set -euo pipefail

# ── Colours ──────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; RESET='\033[0m'

info()    { echo -e "${CYAN}[INFO]${RESET}  $*"; }
success() { echo -e "${GREEN}[OK]${RESET}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${RESET}  $*"; }
error()   { echo -e "${RED}[ERROR]${RESET} $*"; exit 1; }
header()  { echo -e "\n${BOLD}${CYAN}=== $* ===${RESET}"; }

# ── Parse args ───────────────────────────────────────────────────────────────
DEMO_MODE=false
VIDEO_PATH=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --demo)   DEMO_MODE=true; shift ;;
    --video)  VIDEO_PATH="$2"; shift 2 ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,2\}//'
      exit 0 ;;
    *) warn "Unknown argument: $1"; shift ;;
  esac
done

# ── Directory structure ───────────────────────────────────────────────────────
header "Creating directory structure"

DIRS=(
  "data/videos"
  "data/frames"
  "data/events"
  "data/pos"
  "data/output"
  "data/models"
  "logs"
)

for d in "${DIRS[@]}"; do
  mkdir -p "$d"
  success "Created $d"
done

# ── Dependency check ──────────────────────────────────────────────────────────
header "Checking dependencies"

check_cmd() {
  if command -v "$1" &>/dev/null; then
    success "$1 found: $(command -v "$1")"
    return 0
  else
    warn "$1 not found — $2"
    return 1
  fi
}

check_cmd python3      "Install Python 3.9+ from https://python.org"
check_cmd pip3         "Usually bundled with Python"
check_cmd ffmpeg       "sudo apt install ffmpeg  OR  brew install ffmpeg"
check_cmd psql         "sudo apt install postgresql  (optional — needed for DB ingest)"
check_cmd git          "sudo apt install git"

# Python packages
echo ""
info "Checking Python packages..."
REQUIRED_PKGS=(ultralytics opencv-python numpy fastapi uvicorn sqlalchemy psycopg2-binary)
MISSING_PKGS=()

for pkg in "${REQUIRED_PKGS[@]}"; do
  if python3 -c "import ${pkg//-/_}" 2>/dev/null || \
     python3 -c "import ${pkg%%[><=]*}" 2>/dev/null; then
    success "  $pkg"
  else
    warn "  $pkg — MISSING"
    MISSING_PKGS+=("$pkg")
  fi
done

if [[ ${#MISSING_PKGS[@]} -gt 0 ]]; then
  warn "Missing packages detected. Install with:"
  echo -e "  ${YELLOW}pip3 install ${MISSING_PKGS[*]}${RESET}"
fi

# ── Detect uploaded competition files ────────────────────────────────────────
header "Detecting uploaded competition files"

# Video files — move to data/videos/
VIDEO_EXTS=("mp4" "avi" "mov" "mkv" "webm")
FOUND_VIDEOS=()

for ext in "${VIDEO_EXTS[@]}"; do
  while IFS= read -r -d '' f; do
    dest="data/videos/$(basename "$f")"
    if [[ "$f" != "$dest" ]]; then
      cp "$f" "$dest"
      success "Copied video: $f → $dest"
    fi
    FOUND_VIDEOS+=("$dest")
  done < <(find . -maxdepth 2 -name "*.${ext}" ! -path "./data/*" -print0 2>/dev/null)
done

if [[ ${#FOUND_VIDEOS[@]} -eq 0 && -n "$VIDEO_PATH" ]]; then
  if [[ -f "$VIDEO_PATH" ]]; then
    cp "$VIDEO_PATH" "data/videos/"
    FOUND_VIDEOS+=("data/videos/$(basename "$VIDEO_PATH")")
    success "Copied specified video: $VIDEO_PATH"
  else
    warn "Specified video not found: $VIDEO_PATH"
  fi
fi

# POS CSV files
while IFS= read -r -d '' f; do
  dest="data/pos/$(basename "$f")"
  [[ "$f" != "$dest" ]] && cp "$f" "$dest" && success "Copied POS data: $f → $dest"
done < <(find . -maxdepth 2 -name "*.csv" ! -path "./data/*" -print0 2>/dev/null)

# JSON files (events)
while IFS= read -r -d '' f; do
  dest="data/events/$(basename "$f")"
  [[ "$f" != "$dest" ]] && cp "$f" "$dest" && success "Copied events: $f → $dest"
done < <(find . -maxdepth 2 -name "events*.json" ! -path "./data/*" -print0 2>/dev/null)

# ── YOLO model weights ────────────────────────────────────────────────────────
header "YOLO model weights"

MODEL_PATH="data/models/yolov8n.pt"
if [[ -f "$MODEL_PATH" ]]; then
  success "YOLO weights found: $MODEL_PATH"
else
  info "Downloading YOLOv8n weights (~6 MB)..."
  if python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')" 2>/dev/null; then
    mv yolov8n.pt "$MODEL_PATH" 2>/dev/null || true
    success "YOLO weights downloaded → $MODEL_PATH"
  else
    warn "Could not auto-download YOLO weights. Run:"
    echo "  python3 -c \"from ultralytics import YOLO; YOLO('yolov8n.pt')\""
  fi
fi

# ── Demo data generation ──────────────────────────────────────────────────────
if $DEMO_MODE; then
  header "Generating synthetic demo data"
  python3 process_pos_data.py --demo
  success "Demo data written to data/"
fi

# ── store_layout.json check ───────────────────────────────────────────────────
header "Store layout config"
if [[ -f "store_layout.json" ]]; then
  success "store_layout.json found"
  cp store_layout.json data/store_layout.json
else
  warn "store_layout.json not found in repo root"
fi

# ── Summary ───────────────────────────────────────────────────────────────────
header "Setup complete — Ready to run!"

echo ""
echo -e "${BOLD}Next steps:${RESET}"
echo ""

if [[ ${#FOUND_VIDEOS[@]} -gt 0 ]]; then
  echo -e "  ${GREEN}1. Process video:${RESET}"
  echo -e "     python3 pipeline/video_processor.py --input ${FOUND_VIDEOS[0]} \\"
  echo -e "       --output data/events/output_events.json \\"
  echo -e "       --layout data/store_layout.json"
  echo ""
fi

echo -e "  ${GREEN}2. Correlate POS with foot traffic:${RESET}"
echo -e "     python3 process_pos_data.py \\"
echo -e "       --pos data/pos/pos_transactions.csv \\"
echo -e "       --events data/events/output_events.json \\"
echo -e "       --output data/output/conversion_analysis.json"
echo ""

echo -e "  ${GREEN}3. Start FastAPI backend:${RESET}"
echo -e "     uvicorn api.main:app --reload --port 8000"
echo ""

echo -e "  ${GREEN}4. View dashboard:${RESET}"
echo -e "     open http://localhost:3000  (or npm run dev in dashboard/)"
echo ""

echo -e "${CYAN}Tip: Run with --demo to test the full pipeline without real data.${RESET}"
echo ""
