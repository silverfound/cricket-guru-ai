UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Cricket Guru AI</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: #0b1220; color: #e2e8f0; padding-bottom: 40px; }
  .container { max-width: 600px; margin: 0 auto; padding: 12px; }

  .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
  .brand { font-size: 20px; font-weight: 800; color: #00e5a8; letter-spacing: 0.3px; }
  .refresh-btn { background: #172338; color: #94a3b8; border: 1px solid #26354d; padding: 6px 12px; border-radius: 8px; font-size: 13px; cursor: pointer; }

  /* Sleek Single-Line Tabs */
  .tabs { display: flex; gap: 8px; margin-bottom: 16px; }
  .tab {
    flex: 1; display: flex; align-items: center; justify-content: center; gap: 5px;
    padding: 10px 4px; border-radius: 11px; background: #111c2e;
    border: 1px solid #1e2d44; color: #94a3b8; font-weight: 600;
    font-size: 13px; cursor: pointer; transition: all 0.2s ease;
    white-space: nowrap;
  }
  .tab.active {
    background: linear-gradient(135deg, #00e5a8, #00c48c);
    color: #06131c; border-color: #00e5a8; font-weight: 800;
    box-shadow: 0 4px 12px rgba(0, 229, 168, 0.25);
  }
  .tab .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
  .tab .dot.live { background: #ef4444; }
  .tab .dot.up { background: #f59e0b; }
  .tab .dot.fin { background: #22c55e; }
  .tab.active .badge { background: rgba(6, 19, 28, 0.18); color: #06131c; }
  .tab .badge {
    font-size: 11px; background: #172338; color: #cbd5e1;
    padding: 1px 6px; border-radius: 99px; font-weight: 700;
  }

  .card { background: #111c2e; border: 1px solid #1e2d44; border-radius: 14px; padding: 14px; margin-bottom: 14px; box-shadow: 0 4px 14px rgba(0,0,0,0.25); }
  .card-top { font-size: 12px; color: #00d1ff; font-weight: 600; text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 6px; }
  .card-title { font-size: 17px; font-weight: 700; color: #ffffff; margin-bottom: 8px; }
  .card-info { font-size: 13px; color: #94a3b8; margin-bottom: 4px; }
  .card-time { font-size: 13px; color: #facc15; font-weight: 600; margin-top: 6px; margin-bottom: 12px; }
  .predict-btn { width: 100%; background: #00e5a8; color: #06131c; border: none; padding: 11px; border-radius: 10px; font-size: 15px; font-weight: 800; cursor: pointer; }
  .predict-btn:active { opacity: 0.85; }
  .empty { text-align: center; color: #64748b; padding: 40px 10px; font-size: 15px; }

  /* Detail Modal */
  .modal { display: none; position: fixed; inset: 0; background: rgba(3, 7, 18, 0.92); z-index: 100; overflow-y: auto; padding: 14px; }
  .modal.open { display: block; }
  .modal-box { max-width: 600px; margin: 0 auto; background: #0f1a2b; border: 1px solid #24344d; border-radius: 16px; padding: 16px; }
  .modal-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; border-bottom: 1px solid #1e2d44; padding-bottom: 12px; }
  .modal-title { font-size: 17px; font-weight: 800; color: #fff; }
  .modal-sub { font-size: 12px; color: #94a3b8; margin-top: 4px; line-height: 1.4; }
  .close-btn { background: #1e2d44; color: #fff; border: none; width: 32px; height: 32px; border-radius: 8px; font-size: 18px; cursor: pointer; }

  .section { background: #111c2e; border: 1px solid #1e2d44; border-radius: 12px; padding: 12px; margin-bottom: 12px; }
  .section-title { font-size: 13px; font-weight: 700; color: #00e5a8; text-transform: uppercase; margin-bottom: 10px; letter-spacing: 0.4px; }

  .prob-row { display: flex; justify-content: space-between; margin-bottom: 8px; font-weight: 700; font-size: 15px; }
  .prob-bar { display: flex; height: 14px; border-radius: 99px; overflow: hidden; background: #1e2d44; margin-bottom: 10px; }
  .prob-bar .t1 { background: #00e5a8; transition: width 0.3s; }
  .prob-bar .t2 { background: #3b82f6; transition: width 0.3s; }
  .prob-legend { display: flex; justify-content: space-between; font-size: 13px; color: #cbd5e1; }

  /* Cumulative Factor Cards */
  .base-step {
    display: flex; justify-content: space-between; align-items: center;
    background: #172338; border: 1px dashed #2b3d59; border-radius: 9px;
    padding: 8px 10px; margin-bottom: 10px; font-size: 12px; color: #94a3b8;
  }
  .base-step b { color: #e2e8f0; }

  .factor-card {
    background: #0d1726; border: 1px solid #1a293f; border-radius: 10px;
    padding: 9px 10px; margin-bottom: 8px;
  }
  .factor-card:last-child { margin-bottom: 0; }
  .factor-name { color: #e2e8f0; font-weight: 700; font-size: 13px; margin-bottom: 5px; }
  .factor-deltas { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 6px; gap: 6px; }
  .fx-pos { color: #00e5a8; font-weight: 700; }
  .fx-neg { color: #f87171; font-weight: 700; }
  .fx-zero { color: #64748b; font-weight: 600; }

  .factor-after {
    display: flex; justify-content: space-between; align-items: center;
    border-top: 1px solid #1a293f; padding-top: 5px; font-size: 11.5px; color: #94a3b8;
  }
  .after-badge {
    background: #172338; padding: 2px 7px; border-radius: 6px;
    font-weight: 700; color: #e2e8f0;
  }

  .forecast-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .fc-item { background: #172338; border-radius: 8px; padding: 8px; text-align: center; }
  .fc-ov { font-size: 12px; color: #94a3b8; }
  .fc-val { font-size: 16px; font-weight: 800; color: #fff; margin-top: 2px; }

  .manual-box label { display: block; font-size: 12px; color: #94a3b8; margin-bottom: 4px; margin-top: 8px; }
  .manual-box select, .manual-box input { width: 100%; padding: 9px; border-radius: 8px; border: 1px solid #2b3d59; background: #0b1220; color: #fff; font-size: 14px; }
  .apply-btn { width: 100%; margin-top: 10px; background: #3b82f6; color: #fff; border: none; padding: 10px; border-radius: 9px; font-weight: 700; font-size: 14px; cursor: pointer; }
  .chase-result { margin-top: 10px; padding: 10px; background: #172338; border-radius: 8px; font-size: 13px; color: #e2e8f0; line-height: 1.6; }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div class="brand">🏏 Cricket Guru AI</div>
    <button class="refresh-btn" onclick="loadMatches()">Refresh</button>
  </div>

  <div class="tabs">
    <div class="tab active" id="tab-live" onclick="switchTab('live')">
      <span class="dot live"></span> Live <span class="badge" id="cnt-live">0</span>
    </div>
    <div class="tab" id="tab-upcoming" onclick="switchTab('upcoming')">
      <span class="dot up"></span> Upcoming <span class="badge" id="cnt-upcoming">0</span>
    </div>
    <div class="tab" id="tab-finished" onclick="switchTab('finished')">
      <span class="dot fin"></span> Finished <span class="badge" id="cnt-finished">0</span>
    </div>
  </div>

  <div id="match-list"><div class="empty">Loading matches...</div></div>
</div>

<!-- Detail Modal -->
<div class="modal" id="detail-modal">
  <div class="modal-box">
    <div class="modal-header">
      <div>
        <div class="modal-title" id="d-title">Match</div>
        <div class="modal-sub" id="d-sub"></div>
      </div>
      <button class="close-btn" onclick="closeDetail()">✕</button>
    </div>

    <!-- Win Probability -->
    <div class="section">
      <div class="section-title">Final Win Probability</div>
      <div class="prob-row">
        <span id="prob-t1-name">Team 1</span>
        <span id="prob-t2-name">Team 2</span>
      </div>
      <div class="prob-bar">
        <div class="t1" id="prob-bar-t1" style="width:50%"></div>
        <div class="t2" id="prob-bar-t2" style="width:50%"></div>
      </div>
      <div class="prob-legend">
        <span id="prob-t1-val" style="color:#00e5a8">50%</span>
        <span id="prob-t2-val" style="color:#60a5fa">50%</span>
      </div>
    </div>

    <!-- Factor Breakdown Step-by-Step -->
    <div class="section">
      <div class="section-title">Factor Impact (Step-by-Step %)</div>
      <div id="factor-list"></div>
    </div>

    <!-- Score Projection -->
    <div class="section">
      <div class="section-title">Score Projection</div>
      <div style="font-size:14px; margin-bottom:8px;">Projected Total: <b id="proj-total" style="color:#00e5a8">-</b></div>
      <div class="forecast-grid" id="forecast-grid"></div>
    </div>

    <!-- Manual Toss Update -->
    <div class="section manual-box">
      <div class="section-title">Manual Toss Update</div>
      <label>Toss Winner</label>
      <select id="in-toss-winner"></select>
      <label>Toss Decision</label>
      <select id="in-toss-decision">
        <option value="bat">Bat First</option>
        <option value="bowl">Bowl First (Chase)</option>
      </select>
      <button class="apply-btn" onclick="applyToss()">Update With Toss</button>
    </div>

    <!-- Manual Live Score / Chase Re-Forecast -->
    <div class="section manual-box">
      <div class="section-title">Live Score / Chase Re-Forecast</div>
      <label id="lbl-overs">Current Overs</label>
      <input type="number" step="0.1" id="in-overs" value="6">
      <label>Current Runs</label>
      <input type="number" id="in-runs" value="50">
      <label>Wickets Fallen</label>
      <input type="number" id="in-wickets" value="1" min="0" max="9">
      <label>Target (Optional - 2nd Innings Chase)</label>
      <input type="number" id="in-target" placeholder="e.g. 170">
      <button class="apply-btn" onclick="applyLiveScore()">Re-Forecast Score</button>
      <div class="chase-result" id="chase-result" style="display:none;"></div>
    </div>
  </div>
</div>

<script>
let allTabs = { live: [], upcoming: [], finished: [] };
let currentTab = "live";
let currentMatch = null;
const API_BASE = "";

function formatLocalTime(m) {
  if (m.startDate) {
    const ts = parseInt(m.startDate, 10);
    if (!isNaN(ts) && ts > 0) {
      const d = new Date(ts);
      const dateStr = d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
      const timeStr = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
      return `${dateStr}, ${timeStr}`;
    }
  }
  return (m.status || m.state || "").replace("GMT", "Local Time");
}

function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
  document.getElementById("tab-" + tab).classList.add("active");
  renderMatches();
}

async function loadMatches() {
  const list = document.getElementById("match-list");
  list.innerHTML = '<div class="empty">Loading matches...</div>';
  try {
    const res = await fetch(API_BASE + "/matches");
    const data = await res.json();
    allTabs = data.tabs || { live: [], upcoming: [], finished: [] };
    document.getElementById("cnt-live").innerText = allTabs.live.length;
    document.getElementById("cnt-upcoming").innerText = allTabs.upcoming.length;
    document.getElementById("cnt-finished").innerText = allTabs.finished.length;
    renderMatches();
  } catch (e) {
    list.innerHTML = '<div class="empty">Failed to load matches. Check connection.</div>';
  }
}

function renderMatches() {
  const list = document.getElementById("match-list");
  const arr = allTabs[currentTab] || [];
  if (!arr.length) {
    list.innerHTML = '<div class="empty">No matches in this tab right now.</div>';
    return;
  }
  list.innerHTML = arr.map((m, idx) => {
    const timeText = (m.category === "upcoming" || m.category === "live")
      ? formatLocalTime(m)
      : (m.status || m.state || formatLocalTime(m));
    return `
    <div class="card">
      <div class="card-top">${m.league || m.format || "Cricket"}</div>
      <div class="card-title">${m.team1} vs ${m.team2}</div>
      <div class="card-info">🏟️ ${m.venue || "Venue TBA"}</div>
      <div class="card-info">Format: ${m.format || "T20"}</div>
      <div class="card-time">🕒 ${timeText}</div>
      <button class="predict-btn" onclick="openDetail(${idx})">🔮 Predict Winner</button>
    </div>
  `;
  }).join("");
}

function openDetail(idx) {
  currentMatch = allTabs[currentTab][idx];
  const m = currentMatch;
  const pred = m.auto_prediction;

  document.getElementById("d-title").innerText = `${m.team1} vs ${m.team2}`;
  document.getElementById("d-sub").innerText = `${m.format} • ${m.venue || "Venue TBA"} • ${formatLocalTime(m)}`;

  const twSel = document.getElementById("in-toss-winner");
  twSel.innerHTML = `<option value="${m.team1}">${m.team1}</option><option value="${m.team2}">${m.team2}</option>`;

  renderPrediction(m, pred);
  document.getElementById("chase-result").style.display = "none";
  document.getElementById("detail-modal").classList.add("open");
}

function fmtPct(val) {
  const n = Number(val) || 0;
  if (Math.abs(n) < 0.05) return "0%";
  return (n > 0 ? "+" : "") + n + "%";
}

function renderPrediction(m, pred) {
  if (!pred) return;
  const wp = pred.win_probability_pct || {};
  const t1 = m.team1;
  const t2 = m.team2;
  const p1 = wp[t1] ?? 50;
  const p2 = wp[t2] ?? 50;

  document.getElementById("prob-t1-name").innerText = t1;
  document.getElementById("prob-t2-name").innerText = t2;
  document.getElementById("prob-t1-val").innerText = p1 + "%";
  document.getElementById("prob-t2-val").innerText = p2 + "%";
  document.getElementById("prob-bar-t1").style.width = p1 + "%";
  document.getElementById("prob-bar-t2").style.width = p2 + "%";

  // Factor breakdown with before/after
  const fList = document.getElementById("factor-list");
  const factors = pred.factor_breakdown_pct || [];
  let html = `
    <div class="base-step">
      <span>Starting Base Probability</span>
      <span><b>${t1}: 50%</b> vs <b>${t2}: 50%</b></span>
    </div>
  `;

  html += factors.map(f => {
    const e1 = Number(f.team1_effect_pct) || 0;
    const e2 = Number(f.team2_effect_pct) || 0;
    const after1 = f.team1_after_pct ?? p1;
    const after2 = f.team2_after_pct ?? p2;

    const cls1 = Math.abs(e1) < 0.05 ? "fx-zero" : (e1 > 0 ? "fx-pos" : "fx-neg");
    const cls2 = Math.abs(e2) < 0.05 ? "fx-zero" : (e2 > 0 ? "fx-pos" : "fx-neg");

    return `
      <div class="factor-card">
        <div class="factor-name">${f.factor}</div>
        <div class="factor-deltas">
          <span class="${cls1}">${t1}: ${fmtPct(e1)}</span>
          <span class="${cls2}">${t2}: ${fmtPct(e2)}</span>
        </div>
        <div class="factor-after">
          <span>After this factor:</span>
          <span class="after-badge">${t1} ${after1}% | ${t2} ${after2}%</span>
        </div>
      </div>
    `;
  }).join("");

  fList.innerHTML = html;

  // Score projection
  const sp = pred.score_projection || {};
  document.getElementById("proj-total").innerText = sp.projected_total ?? "-";
  const fc = sp.overs_forecast || {};
  document.getElementById("forecast-grid").innerHTML = Object.keys(fc).map(k => `
    <div class="fc-item"><div class="fc-ov">${k}</div><div class="fc-val">${fc[k]}</div></div>
  `).join("");

  const fmt = (m.format || "T20").toUpperCase();
  if (fmt.includes("100")) {
    document.getElementById("lbl-overs").innerText = "Balls Bowled (0-100)";
    document.getElementById("in-overs").value = 25;
  } else {
    document.getElementById("lbl-overs").innerText = "Current Overs";
    document.getElementById("in-overs").value = 6;
  }
}

async function applyToss() {
  if (!currentMatch) return;
  const m = currentMatch;
  const tw = document.getElementById("in-toss-winner").value;
  const td = document.getElementById("in-toss-decision").value;
  const url = `${API_BASE}/predict?team1=${encodeURIComponent(m.team1)}&team2=${encodeURIComponent(m.team2)}&format_type=${encodeURIComponent(m.format || "T20")}&venue=${encodeURIComponent(m.venue || "default")}&toss_winner=${encodeURIComponent(tw)}&toss_decision=${encodeURIComponent(td)}`;
  try {
    const r = await fetch(url);
    const pred = await r.json();
    renderPrediction(m, pred);
  } catch (e) {
    alert("Toss update failed");
  }
}

async function applyLiveScore() {
  if (!currentMatch) return;
  const m = currentMatch;
  const fmt = (m.format || "T20").toUpperCase();
  const oversVal = parseFloat(document.getElementById("in-overs").value || "0");
  const runs = parseInt(document.getElementById("in-runs").value || "0", 10);
  const wkts = parseInt(document.getElementById("in-wickets").value || "0", 10);
  const targetVal = document.getElementById("in-target").value;

  let url = `${API_BASE}/project?format_type=${encodeURIComponent(m.format || "T20")}&current_runs=${runs}&current_wickets=${wkts}&venue=${encodeURIComponent(m.venue || "default")}&team_strength=82`;
  if (fmt.includes("100")) {
    url += `&current_balls=${oversVal}&current_overs=${(oversVal/5).toFixed(1)}`;
  } else {
    url += `&current_overs=${oversVal}`;
  }
  if (targetVal && targetVal.trim() !== "") {
    url += `&target=${parseInt(targetVal, 10)}`;
  }

  try {
    const r = await fetch(url);
    const data = await r.json();
    document.getElementById("proj-total").innerText = data.projected_final_score ?? "-";
    const uf = data.updated_forecasts || {};
    document.getElementById("forecast-grid").innerHTML = Object.keys(uf).map(k => `
      <div class="fc-item"><div class="fc-ov">${k}</div><div class="fc-val">${uf[k]}</div></div>
    `).join("");

    const box = document.getElementById("chase-result");
    if (data.chase_target) {
      box.style.display = "block";
      box.innerHTML = `
        <b>Chase Analysis (Target ${data.chase_target}):</b><br>
        Runs Needed: <b>${data.runs_needed}</b> | Required RR: <b>${data.required_run_rate}</b><br>
        Chasing Team Win: <b style="color:#00e5a8">${data.chasing_team_win_pct}%</b> | Defending Team Win: <b style="color:#60a5fa">${data.defending_team_win_pct}%</b>
      `;
    } else {
      box.style.display = "none";
    }
  } catch (e) {
    alert("Score forecast failed");
  }
}

function closeDetail() {
  document.getElementById("detail-modal").classList.remove("open");
}

loadMatches();
</script>
</body>
</html>
"""
