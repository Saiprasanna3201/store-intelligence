const express = require("express");
const fetch = (...args) => import("node-fetch").then(({ default: f }) => f(...args));

const app = express();
const API_URL = process.env.API_URL || "http://localhost:8000";
const PORT = 3000;

app.get("/", (req, res) => {
  res.send(HTML);
});

// Server-Sent Events: push live metrics every 5s
app.get("/stream/:storeId", async (req, res) => {
  const { storeId } = req.params;
  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");

  const push = async () => {
    try {
      const [metricsR, anomaliesR, funnelR, heatmapR] = await Promise.all([
        fetch(`${API_URL}/stores/${storeId}/metrics`),
        fetch(`${API_URL}/stores/${storeId}/anomalies`),
        fetch(`${API_URL}/stores/${storeId}/funnel`),
        fetch(`${API_URL}/stores/${storeId}/heatmap`),
      ]);
      const data = {
        metrics: await metricsR.json(),
        anomalies: await anomaliesR.json(),
        funnel: await funnelR.json(),
        heatmap: await heatmapR.json(),
        ts: new Date().toISOString(),
      };
      res.write(`data: ${JSON.stringify(data)}\n\n`);
    } catch (e) {
      res.write(`data: ${JSON.stringify({ error: e.message })}\n\n`);
    }
  };

  await push();
  const interval = setInterval(push, 5000);
  req.on("close", () => clearInterval(interval));
});

app.listen(PORT, () => console.log(`Dashboard running at http://localhost:${PORT}`));

// ──────────────────────────────────────────────────────────────────────────────
const HTML = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Apex Retail — Store Intelligence</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #0f1117; color: #e2e8f0; min-height: 100vh; }
  header { background: #1a1d2e; padding: 16px 32px; display: flex; align-items: center; gap: 16px; border-bottom: 1px solid #2d3748; }
  header h1 { font-size: 1.4rem; font-weight: 700; color: #63b3ed; }
  .live-dot { width: 10px; height: 10px; border-radius: 50%; background: #48bb78; animation: pulse 1.5s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.4} }
  .store-select { margin-left: auto; background: #2d3748; border: 1px solid #4a5568; color: #e2e8f0; padding: 6px 12px; border-radius: 6px; font-size: 0.9rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; padding: 24px 32px; }
  .card { background: #1a1d2e; border: 1px solid #2d3748; border-radius: 12px; padding: 20px; }
  .card h3 { font-size: 0.75rem; text-transform: uppercase; letter-spacing: .08em; color: #718096; margin-bottom: 8px; }
  .card .value { font-size: 2.4rem; font-weight: 700; color: #63b3ed; }
  .card .sub { font-size: 0.8rem; color: #718096; margin-top: 4px; }
  .section { padding: 0 32px 24px; }
  .section h2 { font-size: 1rem; font-weight: 600; margin-bottom: 12px; color: #a0aec0; }
  .funnel { display: flex; gap: 8px; align-items: flex-end; height: 120px; }
  .funnel-bar { flex: 1; background: #2b6cb0; border-radius: 6px 6px 0 0; display: flex; flex-direction: column; justify-content: flex-start; align-items: center; padding-top: 8px; transition: height .5s; }
  .funnel-bar span { font-size: 0.7rem; color: #bee3f8; }
  .funnel-bar .count { font-weight: 700; font-size: 1.1rem; }
  .heatmap { display: grid; grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); gap: 8px; }
  .hzone { border-radius: 8px; padding: 12px 8px; text-align: center; font-size: 0.75rem; transition: background .5s; }
  .anomalies { display: flex; flex-direction: column; gap: 8px; }
  .anomaly { border-radius: 8px; padding: 12px 16px; display: flex; align-items: center; gap: 12px; }
  .anomaly.INFO { background: #1a365d; border-left: 4px solid #63b3ed; }
  .anomaly.WARN { background: #744210; border-left: 4px solid #ed8936; }
  .anomaly.CRITICAL { background: #63171b; border-left: 4px solid #fc8181; }
  .badge { font-size: 0.65rem; font-weight: 700; padding: 2px 8px; border-radius: 4px; }
  .badge.INFO { background: #2b6cb0; }
  .badge.WARN { background: #c05621; }
  .badge.CRITICAL { background: #c53030; }
  .anomaly-text { font-size: 0.82rem; flex: 1; }
  .anomaly-action { font-size: 0.75rem; color: #a0aec0; margin-top: 2px; }
  #last-updated { font-size: 0.75rem; color: #4a5568; padding: 8px 32px 16px; }
  .no-data { color: #4a5568; font-style: italic; font-size: 0.9rem; }
</style>
</head>
<body>
<header>
  <div class="live-dot"></div>
  <h1>Apex Retail · Store Intelligence</h1>
  <select class="store-select" id="storeSelect" onchange="switchStore(this.value)">
    <option value="STORE_BLR_002">STORE_BLR_002</option>
    <option value="STORE_BLR_001">STORE_BLR_001</option>
    <option value="STORE_MUM_001">STORE_MUM_001</option>
    <option value="STORE_DEL_001">STORE_DEL_001</option>
  </select>
</header>

<div class="grid">
  <div class="card"><h3>Unique Visitors Today</h3><div class="value" id="uv">—</div><div class="sub">customers (staff excluded)</div></div>
  <div class="card"><h3>Conversion Rate</h3><div class="value" id="cr">—</div><div class="sub">visitors who purchased</div></div>
  <div class="card"><h3>Queue Depth</h3><div class="value" id="qd">—</div><div class="sub">billing zone now</div></div>
  <div class="card"><h3>Abandonment Rate</h3><div class="value" id="ar">—</div><div class="sub">billing queue abandons</div></div>
</div>

<div class="section">
  <h2>Conversion Funnel</h2>
  <div class="funnel" id="funnel"></div>
</div>

<div class="section">
  <h2>Zone Heatmap</h2>
  <div class="heatmap" id="heatmap"></div>
</div>

<div class="section">
  <h2>Active Anomalies</h2>
  <div class="anomalies" id="anomalies"></div>
</div>

<div id="last-updated"></div>

<script>
let es = null;

function switchStore(storeId) {
  if (es) es.close();
  document.getElementById('funnel').innerHTML = '';
  document.getElementById('heatmap').innerHTML = '';
  document.getElementById('anomalies').innerHTML = '';
  es = new EventSource('/stream/' + storeId);
  es.onmessage = (e) => {
    const d = JSON.parse(e.data);
    if (d.error) return;
    updateMetrics(d.metrics);
    updateFunnel(d.funnel);
    updateHeatmap(d.heatmap);
    updateAnomalies(d.anomalies);
    document.getElementById('last-updated').textContent = 'Last updated: ' + new Date(d.ts).toLocaleTimeString();
  };
}

function updateMetrics(m) {
  if (!m) return;
  document.getElementById('uv').textContent = m.unique_visitors ?? '—';
  document.getElementById('cr').textContent = m.conversion_rate !== undefined ? (m.conversion_rate * 100).toFixed(1) + '%' : '—';
  document.getElementById('qd').textContent = m.queue_depth ?? '—';
  document.getElementById('ar').textContent = m.abandonment_rate !== undefined ? (m.abandonment_rate * 100).toFixed(1) + '%' : '—';
}

function updateFunnel(f) {
  if (!f || !f.stages) return;
  const max = Math.max(...f.stages.map(s => s.count), 1);
  document.getElementById('funnel').innerHTML = f.stages.map(s => {
    const pct = Math.max(10, (s.count / max) * 100);
    return \`<div class="funnel-bar" style="height:\${pct}%">
      <span class="count">\${s.count}</span>
      <span>\${s.stage}</span>
      \${s.drop_off_pct > 0 ? '<span>-' + s.drop_off_pct + '%</span>' : ''}
    </div>\`;
  }).join('');
}

function updateHeatmap(h) {
  if (!h || !h.zones || !h.zones.length) {
    document.getElementById('heatmap').innerHTML = '<p class="no-data">No zone data yet</p>';
    return;
  }
  document.getElementById('heatmap').innerHTML = h.zones.map(z => {
    const heat = Math.floor(z.normalised_score);
    const r = Math.floor(heat * 2.55); const b = Math.floor((100 - heat) * 2.55);
    return \`<div class="hzone" style="background:rgba(\${r},80,\${b},0.6)">
      <div style="font-weight:700">\${z.zone_id}</div>
      <div>\${heat}</div>
      <div>\${(z.avg_dwell_ms/1000).toFixed(0)}s avg</div>
    </div>\`;
  }).join('');
}

function updateAnomalies(a) {
  if (!a || !a.anomalies || !a.anomalies.length) {
    document.getElementById('anomalies').innerHTML = '<p class="no-data">No active anomalies</p>';
    return;
  }
  document.getElementById('anomalies').innerHTML = a.anomalies.map(x =>
    \`<div class="anomaly \${x.severity}">
      <span class="badge \${x.severity}">\${x.severity}</span>
      <div>
        <div class="anomaly-text">\${x.description}</div>
        <div class="anomaly-action">→ \${x.suggested_action}</div>
      </div>
    </div>\`
  ).join('');
}

switchStore(document.getElementById('storeSelect').value);
</script>
</body>
</html>`;
