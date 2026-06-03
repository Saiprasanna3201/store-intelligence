# 🏪 Store Intelligence System

> **Real-time retail analytics powered by computer vision — Purple Round 2 Submission**

A production-grade AI system that transforms raw CCTV footage into actionable retail intelligence: foot-traffic heatmaps, zone dwell analytics, conversion funnels, and queue monitoring — all in real time.

---

## 🎯 What It Does

| Capability | Description |
|---|---|
| 👁️ **People Detection** | YOLOv8 detects every person across 4 camera feeds (CAM1, 2, 3, 5) |
| 🔄 **Cross-Camera Tracking** | ByteTrack + Re-ID links the same person across zones |
| 🗺️ **Zone Analytics** | Dwell time, path analysis, and heatmaps per store zone |
| 💰 **Conversion Funnel** | Correlates foot-traffic with POS transactions per hour |
| 📊 **Live Dashboard** | Real-time React dashboard with WebSocket updates |
| ⚠️ **Alerts** | Configurable alerts for queue length, crowd density, anomalies |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         CAMERA LAYER                                │
│                                                                     │
│  [CAM1 Entrance]  [CAM2 Electronics]  [CAM3 Apparel]  [CAM5 Exit] │
└──────────┬────────────────┬────────────────┬──────────────┬────────┘
           │                │                │              │
           ▼                ▼                ▼              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      VIDEO PIPELINE                                 │
│                                                                     │
│  ┌──────────────┐   ┌──────────────┐   ┌────────────────────────┐ │
│  │  YOLOv8      │──▶│  ByteTrack   │──▶│  Zone Classifier       │ │
│  │  (detection) │   │  (tracking)  │   │  (store_layout.json)   │ │
│  └──────────────┘   └──────────────┘   └───────────┬────────────┘ │
└───────────────────────────────────────────────────┬─┘──────────────┘
                                                    │
                        ┌───────────────────────────▼──────────────┐
                        │            EVENT STREAM                   │
                        │  { timestamp, zone, person_id, cam_id }  │
                        └──────────────┬───────────────────────────┘
                                       │
           ┌───────────────────────────┼──────────────────────┐
           ▼                           ▼                       ▼
┌─────────────────┐        ┌──────────────────┐    ┌─────────────────────┐
│  PostgreSQL DB  │        │  POS Correlator  │    │   Alert Engine      │
│  (events +      │        │  process_pos_    │    │   (queue / crowd)   │
│   analytics)    │        │  data.py         │    │                     │
└────────┬────────┘        └────────┬─────────┘    └──────────┬──────────┘
         │                          │                          │
         └──────────────────────────▼──────────────────────────┘
                                    │
                        ┌───────────▼───────────┐
                        │     FastAPI Backend    │
                        │   /api/v1/events       │
                        │   /api/v1/heatmap      │
                        │   /api/v1/conversion   │
                        │   /api/v1/alerts       │
                        │   WebSocket /ws/live   │
                        └───────────┬───────────┘
                                    │
                        ┌───────────▼───────────┐
                        │    React Dashboard     │
                        │  Live heatmap + KPIs   │
                        │  Conversion funnel     │
                        │  Zone dwell charts     │
                        └───────────────────────┘
```

### Store Layout (CAM Coverage)

```
┌──────────────────────────────────────────┐
│          40m × 30m STORE FLOOR           │
│                                          │
│        ┌──────────────┐                  │
│        │   ENTRANCE   │  ← CAM1          │
│        │   (Zone 1)   │                  │
│        └──────────────┘                  │
│                                          │
│  ┌───────────────┐  ┌─────────────────┐  │
│  │  ELECTRONICS  │  │    APPAREL      │  │
│  │   (Zone 2)    │  │    (Zone 3)     │  │
│  │  ← CAM2       │  │     CAM3 →     │  │
│  └───────────────┘  └─────────────────┘  │
│                                          │
│  ┌────────────────────────────────────┐  │
│  │         CHECKOUT / EXIT            │  │
│  │              (Zone 4)  ← CAM5     │  │
│  └────────────────────────────────────┘  │
└──────────────────────────────────────────┘
```

---

## 🚀 Quick Start

### 1. Clone & install

```bash
git clone https://github.com/Saiprasanna3201/store-intelligence.git
cd store-intelligence
pip install -r requirements.txt
```

### 2. Set up data (one command)

```bash
chmod +x setup_data.sh
./setup_data.sh          # auto-detects uploaded files
# OR
./setup_data.sh --demo   # generates synthetic data for testing
```

### 3. Process video footage

```bash
python pipeline/video_processor.py \
  --input  data/videos/store_footage.mp4 \
  --output data/events/events.json \
  --layout store_layout.json
```

### 4. Run POS correlation

```bash
python process_pos_data.py \
  --pos    data/pos/transactions.csv \
  --events data/events/events.json \
  --output data/output/conversion_analysis.json
```

### 5. Start the API

```bash
uvicorn api.main:app --reload --port 8000
# API docs → http://localhost:8000/docs
```

### 6. Launch dashboard

```bash
cd dashboard && npm install && npm run dev
# Open → http://localhost:3000
```

---

## 📁 Project Structure

```
store-intelligence/
├── pipeline/
│   ├── video_processor.py      # YOLOv8 + ByteTrack detection & tracking
│   ├── zone_classifier.py      # Map detections to store zones
│   └── re_id.py                # Cross-camera person re-identification
│
├── api/
│   ├── main.py                 # FastAPI app & WebSocket hub
│   ├── models.py               # SQLAlchemy ORM models
│   ├── routes/
│   │   ├── events.py           # /api/v1/events
│   │   ├── heatmap.py          # /api/v1/heatmap
│   │   ├── conversion.py       # /api/v1/conversion
│   │   └── alerts.py           # /api/v1/alerts
│   └── db.py                   # PostgreSQL connection
│
├── dashboard/                  # React frontend
│   ├── src/
│   │   ├── components/
│   │   │   ├── HeatmapView.jsx
│   │   │   ├── ConversionFunnel.jsx
│   │   │   ├── ZoneDwellChart.jsx
│   │   │   └── AlertPanel.jsx
│   │   └── App.jsx
│   └── package.json
│
├── process_pos_data.py         # ← POS ↔ foot-traffic correlator
├── store_layout.json           # ← Camera zones & positions
├── setup_data.sh               # ← One-script data preparation
├── requirements.txt
└── docker-compose.yml
```

---

## 📊 Sample Output

### Conversion Analysis (`conversion_analysis.json`)

```json
{
  "summary": {
    "total_visitors": 847,
    "total_transactions": 203,
    "total_revenue": 48320.50,
    "conversion_rate": 0.2397,
    "avg_basket_size": 238.03
  },
  "hourly": [
    {
      "hour": "2024-03-15T11:00:00",
      "visitors": 112,
      "transactions": 34,
      "revenue": 8104.20,
      "conversion_rate": 0.3036,
      "avg_basket": 238.36
    }
  ],
  "zone_traffic": {
    "entrance":    { "unique_visitors": 847 },
    "electronics": { "unique_visitors": 621 },
    "apparel":     { "unique_visitors": 534 },
    "checkout":    { "unique_visitors": 203 }
  },
  "peak_analysis": {
    "peak_visitor_hour":     "2024-03-15T13:00:00",
    "peak_visitor_count":    134,
    "best_conversion_hour":  "2024-03-15T11:00:00",
    "best_conversion_rate":  0.3036
  }
}
```

### Foot-Traffic Events (`events.json`)

```json
[
  {
    "timestamp": "2024-03-15T09:14:23",
    "event_type": "zone_entry",
    "zone": "entrance",
    "person_id": 42,
    "camera_id": "CAM1"
  },
  {
    "timestamp": "2024-03-15T09:14:51",
    "event_type": "zone_entry",
    "zone": "electronics",
    "person_id": 42,
    "camera_id": "CAM2"
  }
]
```

---

## 🔌 API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/api/v1/events` | GET | Paginated foot-traffic events |
| `/api/v1/heatmap` | GET | Grid heatmap data for floor map |
| `/api/v1/conversion` | GET | Hourly conversion funnel |
| `/api/v1/alerts` | GET | Active and historical alerts |
| `/api/v1/zones/{zone_id}` | GET | Per-zone analytics |
| `/ws/live` | WS | Real-time event stream |

Full interactive docs at `http://localhost:8000/docs` (Swagger UI).

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql://...` | PostgreSQL connection string |
| `YOLO_MODEL` | `yolov8n.pt` | YOLO model variant (n/s/m/l/x) |
| `CONFIDENCE_THRESHOLD` | `0.45` | Detection confidence cutoff |
| `ALERT_QUEUE_LENGTH` | `8` | Alert when queue exceeds N people |
| `ALERT_CROWD_DENSITY` | `0.7` | Alert when zone density > 70% |
| `CORS_ORIGINS` | `*` | Allowed CORS origins for API |

Copy `.env.example` to `.env` and edit as needed.

---

## 🧪 Testing

```bash
# Unit tests
pytest tests/ -v

# Integration test with demo data
./setup_data.sh --demo
python process_pos_data.py --demo
pytest tests/integration/ -v

# API smoke test
uvicorn api.main:app &
curl http://localhost:8000/api/v1/events | python3 -m json.tool
```

---

## 🐳 Docker

```bash
docker-compose up --build
# API  → http://localhost:8000
# UI   → http://localhost:3000
# DB   → localhost:5432
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Detection | YOLOv8 (Ultralytics) |
| Tracking | ByteTrack |
| Re-ID | OSNet (torchreid) |
| Backend | FastAPI + PostgreSQL |
| ORM | SQLAlchemy |
| Frontend | React + Recharts |
| Real-time | WebSockets |
| Deployment | Docker Compose |

---

## 👤 Author

**Saiprasanna** — [github.com/Saiprasanna3201](https://github.com/Saiprasanna3201)

*Built for Purple Round 2 Hackathon — June 2026*
