UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Cricket Guru AI</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: radial-gradient(circle at top, #101d33 0%, #070d17 70%); color: #e2e8f0; padding-bottom: 40px; min-height: 100vh; }
  .container { max-width: 600px; margin: 0 auto; padding: 12px; }

  .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
  .brand { font-size: 20px; font-weight: 800; background: linear-gradient(90deg, #00e5a8, #38bdf8); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .refresh-btn { background: #142238; color: #94a3b8; border: 1px solid #263854; padding: 6px 12px; border-radius: 8px; font-size: 13px; cursor: pointer; }

  /* Tabs */
  .tabs { display: flex; gap: 8px; margin-bottom: 16px; }
  .tab { flex: 1; display: flex; align-items: center; justify-content: center; gap: 5px; padding: 10px 4px; border-radius: 12px; background: #101b2d; border: 1px solid #1e2f48; color: #94a3b8; font-weight: 600; font-size: 13px; cursor: pointer; transition: all 0.2s ease; white-space: nowrap; }
  .tab.active { background: linear-gradient(135deg, #00e5a8, #00b894); color: #05131c; border-color: #00e5a8; font-weight: 800; box-shadow: 0 4px 14px rgba(0, 229, 168, 0.28); }
  .tab .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
  .tab .dot.live { background: #ef4444; }
  .tab .dot.up { background: #f59e0b; }
  .tab .dot.fin { background: #22c55e; }
  .tab .badge { font-size: 11px; background: #17263c; color: #cbd5e1; padding: 1px 6px; border-radius: 99px; font-weight: 700; }
  .tab.active .badge { background: rgba(6, 19, 28, 0.18); color: #06131c; }

  /* Match Cards */
  .card { background: linear-gradient(160deg, #111d30, #0c1524); border: 1px solid #1f304a; border-radius: 16px; padding: 15px; margin-bottom: 14px; box-shadow: 0 6px 18px rgba(0,0,0,0.35); }
  .card-top { display: inline-block; font-size: 11px; color: #00d1ff; background: rgba(0, 209, 255, 0.1); border: 1px solid rgba(0, 209, 255, 0.25); padding: 3px 8px; border-radius: 6px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 8px; }
  .card-title { font-size: 18px; font-weight: 800; color: #ffffff; margin-bottom: 8px; }
  .card-info { font-size: 13px; color: #94a3b8; margin-bottom: 4px; }
  .card-time { display: inline-block; font-size: 12.5px; color: #fbbf24; background: rgba(251, 191, 36, 0.1); border: 1px solid rgba(251, 191, 36, 0.22); padding: 4px 9px; border-radius: 8px; font-weight: 600; margin-top: 6px; margin-bottom: 12px; }
  .predict-btn { width: 100%; background: linear-gradient(90deg, #00e5a8, #00c896); color: #05131c; border: none; padding: 12px; border-radius: 11px; font-size: 15px; font-weight: 800; cursor: pointer; box-shadow: 0 4px 12px rgba(0, 229, 168, 0.2); }
  .predict-btn:active { transform: scale(0.99); }
  .empty { text-align: center; color: #64748b; padding: 40px 10px; font-size: 15px; }

  /* Modal */
  .modal { display: none; position: fixed; inset: 0; background: rgba(3, 7, 18, 0.94); z-index: 100; overflow-y: auto; padding: 12px; backdrop-filter: blur(4px); }
  .modal.open { display: block; }
  .modal-box { max-width: 600px; margin: 0 auto; background: #0c1626; border: 1px solid #233652; border-radius: 18px; padding: 16px; box-shadow: 0 12px 32px rgba(0,0,0,0.6); }
  .modal-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 14px; border-bottom: 1px solid #1c2c44; padding-bottom: 12px; }
  .modal-title { font-size: 18px; font-weight: 800; color: #fff; }
  .modal-sub { font-size: 12px; color: #94a3b8; margin-top: 5px; line-height: 1.4; }
  .close-btn { background: #1a2a42; color: #fff; border: none; width: 34px; height: 34px; border-radius: 9px; font-size: 18px; cursor: pointer; }

  .section { background: linear-gradient(170deg, #111e33, #0d1728); border: 1px solid #1e304a; border-radius: 14px; padding: 14px; margin-bottom: 14px; }
  .section-title { display: flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 800; color: #00e5a8; text-transform: uppercase; margin-bottom: 12px; letter-spacing: 0.6px; }

  /* Final Probability */
  .prob-row { display: flex; justify-content: space-between; margin-bottom: 8px; font-weight: 800; font-size: 15.5px; }
  .team-lead { color: #00e5a8; text-shadow: 0 0 10px rgba(0,229,168,0.25); }
  .team-trail { color: #f87171; text-shadow: 0 0 10px rgba(248,113,113,0.2); }
  .prob-bar { display: flex; height: 16px; border-radius: 99px; overflow: hidden; background: #1e2d44; margin-bottom: 10px; padding: 2px; gap: 2px; }
  .prob-bar .t1 { background: linear-gradient(90deg, #00e5a8, #34d399); border-radius: 99px; transition: width 0.35s ease; }
  .prob-bar .t2 { background: linear-gradient(90deg, #60a5fa, #3b82f6); border-radius: 99px; transition: width 0.35s ease; }
  .prob-legend { display: flex; justify-content: space-between; font-size: 13.5px; font-weight: 700; }

  /* Step-by-Step Factor Cards */
  .base-step {
    display: flex; justify-content: space-between; align-items: center;
    background: rgba(23, 35, 56, 0.6); border: 1px dashed #2d4264; border-radius: 11px;
    padding: 10px 12px; margin-bottom: 12px; font-size: 12.5px; color: #94a3b8;
  }

  .factor-card {
    position: relative;
    background: linear-gradient(145deg, #101d31, #0b1424);
    border: 1px solid #1e314d;
    border-left: 4px solid #38bdf8;
    border-radius: 12px;
    padding: 11px 12px;
    margin-bottom: 10px;
    box-shadow: 0 4px 10px rgba(0,0,0,0.2);
  }
  .factor-card:last-child { margin-bottom: 0; }

  .factor-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 8px; }
  .factor-name { color: #f1f5f9; font-weight: 700; font-size: 13.5px; }
  .factor-tag { font-size: 10px; font-weight: 800; padding: 2px 7px; border-radius: 99px; background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); text-transform: uppercase; }

  .factor-deltas { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 9px; }
  .delta-pill {
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 12px; font-weight: 800; padding: 4px 9px; border-radius: 8px;
  }
  .pill-pos { background: rgba(0, 229, 168, 0.14); color: #00e5a8; border: 1px solid rgba(0, 229, 168, 0.3); }
  .pill-neg { background: rgba(248, 113, 113, 0.14); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.3); }
  .pill-zero { background: rgba(148, 163, 184, 0.12); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.2); }

  .step-bar-wrap { height: 7px; background: #17253a; border-radius: 99px; overflow: hidden; display: flex; margin-bottom: 8px; }
  .step-bar-t1 { background: #00e5a8; transition: width 0.3s; }
  .step-bar-t2 { background: #3b82f6; transition: width 0.3s; }

  .factor-after {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    font-size: 11.5px; color: #94a3b8;
    background: rgba(8, 14, 25, 0.7);
    padding: 6px 9px;
    border-radius: 8px;
    border: 1px solid #182840;
  }
  .after-teams { display: flex; gap: 6px; font-weight: 800; font-size: 12px; }
  .after-green { color: #00e5a8; }
  .after-red { color: #f87171; }

  /* Score Projection */
  .proj-total-box { display: flex; justify-content: space-between; align-items: center; background: rgba(0, 229, 168, 0.08); border: 1px solid rgba(0, 229, 168, 0.25); padding: 9px 12px; border-radius: 10px; margin-bottom: 10px; }
  .proj-total-val { font-size: 22px; font-weight: 900; color: #00e5a8; }
  .forecast-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .fc-item { background: linear-gradient(145deg, #17263d, #101c2e); border: 1px solid #223654; border-radius: 10px; padding: 9px; text-align: center; }
  .fc-ov { font-size: 11.5px; color: #94a3b8; font-weight: 600; }
  .fc-val { font-size: 17px; font-weight: 800; color: #fff; margin-top: 2px; }

  /* Manual Boxes */
  .manual-box label { display: block; font-size: 12px; color: #94a3b8; margin-bottom: 4px; margin-top: 9px; font-weight: 600; }
  .manual-box select, .manual-box input { width: 100%; padding: 10px; border-radius: 9px; border: 1px solid #2b3f5e; background: #0a1322; color: #fff; font-size: 14px; }
  .apply-btn { width: 100%; margin-top: 12px; background: linear-gradient(90deg, #3b82f6, #2563eb); color: #fff; border: none; padding: 11px; border-radius: 10px; font-weight: 800; font-size: 14px; cursor: pointer; }
  .chase-result { margin-top: 10px; padding: 10px; background: #142238; border: 1px solid #233857; border-radius: 9px; font-size: 13px; color: #e2e8f0; line-height: 1.6; }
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
      <div class="section-title">🏆 Final Win Probability</div>
      <div class="prob-row">
        <span id="prob-t1-name">Team 1</span>
        <span id="prob-t2-name">Team 2</span>
      </div>
      <div class="prob-bar">
        <div class="t1" id="prob-bar-t1" style="width:50%"></div>
        <div class="t2" id="prob-bar-t2" style="width:50%"></div>
      </div>
      <div class="prob-legend">
        <span id="prob-t1-val">50%</span>
        <span id="prob-t2-val">50%</span>
      </div>
    </div>

    <!-- Factor Breakdown -->
    <div class="section">
      <div class="section-title">📊 Factor Impact (Step-by-Step %)</div>
      <div id="factor-list"></div>
    </div>

    <!-- Score Projection -->
    <div class="section">
      <div class="section-title">🎯 Score Projection</div>
      <div class="proj-total-box">
        <span style="font-size:13px; color:#cbd5e1; font-weight:600;">Projected Total</span>
        <span class="proj-total-val" id="proj-total">-</span>
      </div>
      <div class="forecast-grid" id="forecast-grid"></div>
    </div>

    <!-- Manual Toss Update -->
    <div class="section manual-box">
      <div class="section-title">🎲 Manual Toss Update</div>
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
      <div class="section-title">⚡ Live Score / Chase Re-Forecast</div>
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

function getLeadTrailClasses(p1, p2) {
  if (p1 > p2) return ["team-lead", "team-trail"];
  if (p2 > p1) return ["team-trail", "team-lead"];
  return ["", ""];
}

function renderPrediction(m, pred) {
  if (!pred) return;
  const wp = pred.win_probability_pct || {};
  const t1 = m.team1;
  const t2 = m.team2;
  const p1 = Number(wp[t1] ?? 50);
  const p2 = Number(wp[t2] ?? 50);

  const [c1, c2] = getLeadTrailClasses(p1, p2);
  const n1 = document.getElementById("prob-t1-name");
  const n2 = document.getElementById("prob-t2-name");
  const v1 = document.getElementById("prob-t1-val");
  const v2 = document.getElementById("prob-t2-val");

  n1.innerText = t1;
  n2.innerText = t2;
  n1.className = c1;
  n2.className = c2;
  v1.innerText = p1 + "%";
  v2.innerText = p2 + "%";
  v1.className = c1;
  v2.className = c2;
  document.getElementById("prob-bar-t1").style.width = p1 + "%";
  document.getElementById("prob-bar-t2").style.width = p2 + "%";

  // Factor breakdown
  const fList = document.getElementById("factor-list");
  const factors = pred.factor_breakdown_pct || [];
  let html = `
    <div class="base-step">
      <span>🏁 Starting Base Probability</span>
      <span><b style="color:#fff">${t1}: 50%</b> vs <b style="color:#fff">${t2}: 50%</b></span>
    </div>
  `;

  html += factors.map((f, i) => {
    const e1 = Number(f.team1_effect_pct) || 0;
    const e2 = Number(f.team2_effect_pct) || 0;
    const after1 = Number(f.team1_after_pct ?? p1);
    const after2 = Number(f.team2_after_pct ?? p2);

    const pill1 = Math.abs(e1) < 0.05 ? "pill-zero" : (e1 > 0 ? "pill-pos" : "pill-neg");
    const pill2 = Math.abs(e2) < 0.05 ? "pill-zero" : (e2 > 0 ? "pill-pos" : "pill-neg");

    const after1Cls = after1 > after2 ? "after-green" : (after1 < after2 ? "after-red" : "");
    const after2Cls = after2 > after1 ? "after-green" : (after2 < after1 ? "after-red" : "");

    return `
      <div class="factor-card">
        <div class="factor-head">
          <span class="factor-name">${f.factor}</span>
          <span class="factor-tag">Step ${i+1}</span>
        </div>
        <div class="factor-deltas">
          <span class="delta-pill ${pill1}">${t1}: ${fmtPct(e1)}</span>
          <span class="delta-pill ${pill2}">${t2}: ${fmtPct(e2)}</span>
        </div>
        <div class="step-bar-wrap">
          <div class="step-bar-t1" style="width:${after1}%"></div>
          <div class="step-bar-t2" style="width:${after2}%"></div>
        </div>
        <div class="factor-after">
          <span>After step ${i+1}:</span>
          <span class="after-teams">
            <span class="${after1Cls}">${t1} ${after1}%</span>
            <span style="color:#64748b">|</span>
            <span class="${after2Cls}">${t2} ${after2}%</span>
          </span>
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
