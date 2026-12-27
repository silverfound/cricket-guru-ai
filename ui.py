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
  .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
  .brand { font-size: 20px; font-weight: 800; background: linear-gradient(90deg, #00e5a8, #38bdf8); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
  .refresh-btn { background: #142238; color: #94a3b8; border: 1px solid #263854; padding: 6px 12px; border-radius: 8px; font-size: 13px; cursor: pointer; }
  .acc-bar { display: flex; justify-content: space-between; align-items: center; gap: 8px; background: linear-gradient(145deg, #111e33, #0c1627); border: 1px solid #1f3350; border-radius: 12px; padding: 9px 12px; margin-bottom: 12px; font-size: 13px; }
  .acc-label { color: #94a3b8; font-weight: 700; }
  .acc-value { font-weight: 800; color: #00e5a8; text-align: right; }
  .acc-pending { color: #facc15; font-weight: 800; }
  .tabs { display: flex; gap: 8px; margin-bottom: 16px; }
  .tab { flex: 1; display: flex; align-items: center; justify-content: center; gap: 5px; padding: 10px 4px; border-radius: 12px; background: #101b2d; border: 1px solid #1e2f48; color: #94a3b8; font-weight: 600; font-size: 13px; cursor: pointer; white-space: nowrap; }
  .tab.active { background: linear-gradient(135deg, #00e5a8, #00b894); color: #05131c; border-color: #00e5a8; font-weight: 800; }
  .tab .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
  .tab .dot.live { background: #ef4444; }
  .tab .dot.up { background: #f59e0b; }
  .tab .dot.fin { background: #22c55e; }
  .tab .badge { font-size: 11px; background: #17263c; color: #cbd5e1; padding: 1px 6px; border-radius: 99px; font-weight: 700; }
  .tab.active .badge { background: rgba(6, 19, 28, 0.18); color: #06131c; }
  .card { background: linear-gradient(160deg, #111d30, #0c1524); border: 1px solid #1f304a; border-radius: 16px; padding: 15px; margin-bottom: 14px; }
  .card-top { display: inline-block; font-size: 11px; color: #00d1ff; background: rgba(0, 209, 255, 0.1); border: 1px solid rgba(0, 209, 255, 0.25); padding: 3px 8px; border-radius: 6px; font-weight: 700; text-transform: uppercase; margin-bottom: 8px; }
  .card-title { font-size: 18px; font-weight: 800; color: #ffffff; margin-bottom: 8px; line-height: 1.3; }
  .card-info { font-size: 13px; color: #94a3b8; margin-bottom: 4px; }
  .card-time { display: inline-block; font-size: 12.5px; color: #fbbf24; background: rgba(251, 191, 36, 0.1); border: 1px solid rgba(251, 191, 36, 0.22); padding: 4px 9px; border-radius: 8px; font-weight: 600; margin-top: 6px; margin-bottom: 12px; }
  .predict-btn { width: 100%; background: linear-gradient(90deg, #00e5a8, #00c896); color: #05131c; border: none; padding: 12px; border-radius: 11px; font-size: 15px; font-weight: 800; cursor: pointer; }
  .empty { text-align: center; color: #64748b; padding: 40px 10px; font-size: 15px; }
  .modal { display: none; position: fixed; inset: 0; background: rgba(3, 7, 18, 0.94); z-index: 100; overflow-y: auto; padding: 12px; }
  .modal.open { display: block; }
  .modal-box { max-width: 600px; margin: 0 auto; background: #0c1626; border: 1px solid #233652; border-radius: 18px; padding: 16px; }
  .modal-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; margin-bottom: 14px; border-bottom: 1px solid #1c2c44; padding-bottom: 12px; }
  .modal-title { font-size: 17px; font-weight: 800; color: #fff; line-height: 1.3; }
  .modal-sub { font-size: 12px; color: #94a3b8; margin-top: 5px; line-height: 1.4; }
  .close-btn { background: #1a2a42; color: #fff; border: none; min-width: 34px; height: 34px; border-radius: 9px; font-size: 18px; cursor: pointer; flex-shrink: 0; }
  .section { background: linear-gradient(170deg, #111e33, #0d1728); border: 1px solid #1e304a; border-radius: 14px; padding: 14px; margin-bottom: 14px; }
  .section-title { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 12.5px; font-weight: 800; color: #00e5a8; text-transform: uppercase; margin-bottom: 12px; letter-spacing: 0.6px; }
  .live-badge { font-size: 10px; background: rgba(59, 130, 246, 0.2); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.4); padding: 2px 7px; border-radius: 99px; text-transform: none; }
  .prob-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; margin-bottom: 8px; font-weight: 800; font-size: 14.5px; }
  .prob-row span { flex: 1; line-height: 1.25; }
  .prob-row span:last-child { text-align: right; }
  .team-lead { color: #00e5a8; }
  .team-trail { color: #f87171; }
  .prob-bar { display: flex; height: 16px; border-radius: 99px; overflow: hidden; background: #1e2d44; margin-bottom: 10px; padding: 2px; gap: 2px; }
  .prob-bar .t1 { background: linear-gradient(90deg, #00e5a8, #34d399); border-radius: 99px; }
  .prob-bar .t2 { background: linear-gradient(90deg, #60a5fa, #3b82f6); border-radius: 99px; }
  .prob-legend { display: flex; justify-content: space-between; gap: 10px; font-size: 13.5px; font-weight: 700; }
  .base-step { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; background: rgba(23, 35, 56, 0.6); border: 1px dashed #2d4264; border-radius: 11px; padding: 10px 12px; margin-bottom: 12px; font-size: 12.5px; color: #94a3b8; }
  .factor-card { background: linear-gradient(145deg, #101d31, #0b1424); border: 1px solid #1e314d; border-left: 4px solid #38bdf8; border-radius: 12px; padding: 11px 12px; margin-bottom: 10px; }
  .factor-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 8px; }
  .factor-name { color: #f1f5f9; font-weight: 700; font-size: 13.5px; line-height: 1.3; }
  .factor-tag { font-size: 10px; font-weight: 800; padding: 2px 7px; border-radius: 99px; background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); text-transform: uppercase; }
  .factor-deltas { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 9px; flex-wrap: wrap; }
  .delta-pill { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 800; padding: 4px 9px; border-radius: 8px; }
  .pill-pos { background: rgba(0, 229, 168, 0.14); color: #00e5a8; border: 1px solid rgba(0, 229, 168, 0.3); }
  .pill-neg { background: rgba(248, 113, 113, 0.14); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.3); }
  .pill-zero { background: rgba(148, 163, 184, 0.12); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.2); }
  .step-bar-wrap { height: 7px; background: #17253a; border-radius: 99px; overflow: hidden; display: flex; margin-bottom: 8px; }
  .step-bar-t1 { background: #00e5a8; }
  .step-bar-t2 { background: #3b82f6; }
  .factor-after { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11.5px; color: #94a3b8; background: rgba(8, 14, 25, 0.7); padding: 6px 9px; border-radius: 8px; border: 1px solid #182840; }
  .after-teams { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; font-weight: 800; font-size: 12px; }
  .after-green { color: #00e5a8; }
  .after-red { color: #f87171; }
  .innings-card { background: rgba(10, 19, 34, 0.85); border: 1px solid #223856; border-radius: 11px; padding: 11px; margin-bottom: 10px; }
  .innings-title { font-size: 12px; font-weight: 800; color: #38bdf8; text-transform: uppercase; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
  .forecast-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .fc-item { background: linear-gradient(145deg, #17263d, #101c2e); border: 1px solid #223654; border-radius: 10px; padding: 9px; text-align: center; cursor: pointer; position: relative; }
  .fc-item.selected { border-color: #00e5a8; box-shadow: 0 0 0 1px #00e5a8; }
  .fc-ov { font-size: 11.5px; color: #94a3b8; font-weight: 600; }
  .fc-val { font-size: 17px; font-weight: 800; color: #fff; margin-top: 2px; }
  .fc-lock { font-size: 9px; color: #facc15; font-weight: 800; margin-top: 2px; }
  .live-input-box { background: rgba(10, 19, 34, 0.85); border: 1px solid #223856; border-radius: 11px; padding: 11px; margin-top: 10px; }
  .live-input-title { font-size: 11.5px; font-weight: 800; color: #38bdf8; text-transform: uppercase; margin-bottom: 8px; }
  .auto-live-banner { display: none; font-size: 11.5px; font-weight: 700; color: #00e5a8; background: rgba(0, 229, 168, 0.12); border: 1px solid rgba(0, 229, 168, 0.35); padding: 6px 9px; border-radius: 8px; margin-bottom: 8px; text-align: center; }
  .auto-live-banner.active { display: block; }
  .input-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .input-field label { display: block; font-size: 11px; color: #94a3b8; margin-bottom: 3px; font-weight: 600; }
  .input-field input, .input-field select { width: 100%; padding: 8px; border-radius: 8px; border: 1px solid #2b3f5e; background: #070e1a; color: #fff; font-size: 14px; font-weight: 700; }
  .target-row { margin-top: 8px; }
  .apply-btn { width: 100%; margin-top: 10px; background: linear-gradient(90deg, #3b82f6, #2563eb); color: #fff; border: none; padding: 10px; border-radius: 9px; font-weight: 800; font-size: 13.5px; cursor: pointer; }
  .clear-btn { width: 100%; margin-top: 6px; background: transparent; color: #94a3b8; border: 1px solid #283c59; padding: 8px; border-radius: 8px; font-size: 12px; cursor: pointer; }
  .chase-dashboard { display: none; background: rgba(59, 130, 246, 0.08); border: 1px solid rgba(59, 130, 246, 0.3); border-radius: 11px; padding: 12px; margin-bottom: 10px; }
  .chase-dashboard.active { display: block; }
  .chase-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 10px; }
  .chase-stat-box { background: #101d31; border: 1px solid #223654; border-radius: 9px; padding: 8px; text-align: center; }
  .chase-stat-lbl { font-size: 10.5px; color: #94a3b8; }
  .chase-stat-val { font-size: 16px; font-weight: 800; color: #fff; margin-top: 2px; }
  .manual-box label { display: block; font-size: 12px; color: #94a3b8; margin-bottom: 4px; margin-top: 9px; font-weight: 600; }
  .manual-box select { width: 100%; padding: 10px; border-radius: 9px; border: 1px solid #2b3f5e; background: #0a1322; color: #fff; font-size: 14px; }
  .result-box { background: rgba(0, 229, 168, 0.08); border: 1px solid rgba(0, 229, 168, 0.35); border-radius: 14px; padding: 16px; text-align: center; margin-bottom: 14px; }
  .result-title { font-size: 18px; font-weight: 800; color: #00e5a8; margin-bottom: 6px; }
  .result-status { font-size: 14px; color: #e2e8f0; line-height: 1.5; }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div class="brand">🏏 Cricket Guru AI</div>
    <button class="refresh-btn" onclick="loadMatches()">Refresh</button>
  </div>
  <div class="acc-bar">
    <span class="acc-label">🤖 AI Accuracy:</span>
    <span class="acc-value" id="acc-text">0 / 0 Correct (0%) | <span class="acc-pending">0 Pending</span></span>
  </div>
  <div class="tabs">
    <div class="tab active" id="tab-live" onclick="switchTab('live')"><span class="dot live"></span> Live <span class="badge" id="cnt-live">0</span></div>
    <div class="tab" id="tab-upcoming" onclick="switchTab('upcoming')"><span class="dot up"></span> Upcoming <span class="badge" id="cnt-upcoming">0</span></div>
    <div class="tab" id="tab-finished" onclick="switchTab('finished')"><span class="dot fin"></span> Finished <span class="badge" id="cnt-finished">0</span></div>
  </div>
  <div id="match-list"><div class="empty">Loading matches...</div></div>
</div>

<div class="modal" id="detail-modal">
  <div class="modal-box">
    <div class="modal-header">
      <div>
        <div class="modal-title" id="d-title">Match</div>
        <div class="modal-sub" id="d-sub"></div>
      </div>
      <button class="close-btn" onclick="closeDetail()">✕</button>
    </div>

    <div id="finished-box" style="display:none;">
      <div class="result-box">
        <div class="result-title">✅ Match Finished</div>
        <div class="result-status" id="result-status-text">-</div>
      </div>
    </div>

    <div id="live-sections">
      <div class="section">
        <div class="section-title">
          <span>🏆 Match Win Probability</span>
          <span class="live-badge" id="wp-mode-badge" style="display:none;">Live Updated</span>
        </div>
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

      <div class="section">
        <div class="section-title"><span>📊 Pre-Match Factor Impact (Step-by-Step %)</span></div>
        <div id="factor-list"></div>
      </div>

      <div class="section">
        <div class="section-title"><span>🎯 Score Projection & Live Tracker</span></div>

        <div style="margin-bottom:10px;">
          <label style="display:block; font-size:12px; color:#94a3b8; margin-bottom:4px; font-weight:600;">First Innings Batting Team (Auto from Toss, can change)</label>
          <select id="sel-first-bat" onchange="changeFirstBat()" style="width:100%; padding:9px; border-radius:8px; border:1px solid #2b3f5e; background:#0a1322; color:#fff; font-size:14px;"></select>
        </div>

        <!-- 1st Innings Card -->
        <div class="innings-card" id="first-innings-card">
          <div class="innings-title">
            <span>1st Innings – <span id="first-team-lbl">-</span></span>
          </div>
          <div class="forecast-grid" id="first-forecast-grid"></div>
        </div>

        <!-- 2nd Innings Card -->
        <div class="innings-card" id="second-innings-card" style="display:none;">
          <div class="innings-title">
            <span>2nd Innings – <span id="second-team-lbl">-</span></span>
          </div>
          <div class="forecast-grid" id="second-forecast-grid"></div>
          <div class="chase-dashboard" id="chase-dashboard" style="margin-top:10px; margin-bottom:0;">
            <div style="font-size:12px; font-weight:800; color:#60a5fa; margin-bottom:8px; text-transform:uppercase;">⚡ Chase Analysis</div>
            <div class="chase-stats">
              <div class="chase-stat-box"><div class="chase-stat-lbl">Target</div><div class="chase-stat-val" id="ch-target">-</div></div>
              <div class="chase-stat-box"><div class="chase-stat-lbl">Runs Needed</div><div class="chase-stat-val" id="ch-needed" style="color:#facc15">-</div></div>
              <div class="chase-stat-box"><div class="chase-stat-lbl">Required RR</div><div class="chase-stat-val" id="ch-rrr" style="color:#f87171">-</div></div>
            </div>
            <div style="font-size:12px; color:#cbd5e1; text-align:center;" id="ch-summary-line"></div>
          </div>
        </div>

        <div class="live-input-box">
          <div class="live-input-title">⚡ Live Score Input (Auto / Manual)</div>
          <div class="auto-live-banner" id="auto-live-banner">🟢 Auto-synced from Cricbuzz Live Score</div>

          <div class="input-grid" style="grid-template-columns:1fr 1fr;">
            <div class="input-field">
              <label>Innings</label>
              <select id="in-innings" onchange="onInningsChange()">
                <option value="1st">1st Innings</option>
                <option value="2nd">2nd Innings</option>
              </select>
            </div>
            <div class="input-field">
              <label>Completed Overs</label>
              <select id="in-overs-select"></select>
            </div>
          </div>

          <div class="input-grid" style="margin-top:8px;">
            <div class="input-field">
              <label>Runs</label>
              <input type="number" id="in-runs" value="50">
            </div>
            <div class="input-field">
              <label>Wickets</label>
              <input type="number" id="in-wickets" value="1" min="0" max="9">
            </div>
            <div class="input-field">
              <label>Target (2nd inn)</label>
              <input type="number" id="in-target" placeholder="e.g. 251">
            </div>
          </div>

          <button class="apply-btn" onclick="applyLiveScore()">Update Forecast & Win %</button>
          <button class="clear-btn" onclick="resetLiveTracker()">Reset to Pre-Match Forecast</button>
        </div>
      </div>

      <div class="section manual-box">
        <div class="section-title"><span>🎲 Manual Toss Update</span></div>
        <label>Toss Winner</label>
        <select id="in-toss-winner"></select>
        <label>Toss Decision</label>
        <select id="in-toss-decision">
          <option value="bat">Bat First</option>
          <option value="bowl">Bowl First (Chase)</option>
        </select>
        <button class="apply-btn" onclick="applyToss()">Update Pre-Match With Toss</button>
      </div>
    </div>
  </div>
</div>

<script>
let allTabs = { live: [], upcoming: [], finished: [] };
let currentTab = "live";
let currentMatch = null;
let currentPred = null;
const API_BASE = "";

function norm(s) { return String(s || "").trim().toLowerCase(); }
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
function getMatchFmt(m) {
  const f = (m.format || "T20").toUpperCase();
  if (f.includes("ODI") || f.includes("50")) return "ODI";
  if (f.includes("100") || f.includes("HUNDRED")) return "100BALL";
  return "T20";
}
function getCheckpointKeys(fmt) {
  if (fmt === "ODI") return ["10 overs","20 overs","30 overs","35 overs","40 overs","50 overs"];
  if (fmt === "100BALL") return ["25 balls","50 balls","75 balls","100 balls"];
  return ["6 overs","10 overs","15 overs","20 overs"];
}
function defaultState() {
  return { tossWinner:"", tossDecision:"bat", firstBat:"", firstInnings:{}, secondInnings:{}, target:"", innings:"1st" };
}
function stateKey(id) { return "cg_state_" + id; }
function loadState(id) {
  try {
    const raw = localStorage.getItem(stateKey(id));
    if (raw) {
      const obj = JSON.parse(raw);
      return Object.assign(defaultState(), obj);
    }
  } catch(e) {}
  return defaultState();
}
function saveState(id, st) { try { localStorage.setItem(stateKey(id), JSON.stringify(st)); } catch(e) {} }
function clearState(id) { try { localStorage.removeItem(stateKey(id)); } catch(e) {} }

function populateOversSelect(fmt, innings, selectedVal) {
  const sel = document.getElementById("in-overs-select");
  let opts = [];
  if (innings === "2nd") opts.push({ value: 0, label: "Innings break (0 overs)" });
  else opts.push({ value: 0, label: "0 overs" });
  getCheckpointKeys(fmt).forEach(k => opts.push({ value: parseFloat(k), label: k }));
  sel.innerHTML = opts.map(o => `<option value="${o.value}">${o.label}</option>`).join("");
  if (selectedVal !== undefined && selectedVal !== null && !isNaN(selectedVal)) sel.value = String(selectedVal);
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
    const acc = data.ai_accuracy || { correct:0, total:0, pct:0, pending:0 };
    document.getElementById("acc-text").innerHTML =
      `${acc.correct} / ${acc.total} Correct (${acc.pct}%) | <span class="acc-pending">${acc.pending} Pending</span>`;
    document.getElementById("cnt-live").innerText = allTabs.live.length;
    document.getElementById("cnt-upcoming").innerText = allTabs.upcoming.length;
    document.getElementById("cnt-finished").innerText = allTabs.finished.length;
    allTabs.finished.forEach(fm => clearState(String(fm.id)));
    renderMatches();
  } catch (e) {
    list.innerHTML = '<div class="empty">Failed to load matches. Check connection.</div>';
  }
}
function renderMatches() {
  const list = document.getElementById("match-list");
  const arr = allTabs[currentTab] || [];
  if (!arr.length) { list.innerHTML = '<div class="empty">No matches in this tab right now.</div>'; return; }
  list.innerHTML = arr.map((m, idx) => {
    const isFin = m.category === "finished";
    const timeText = isFin ? (m.status || m.state || formatLocalTime(m)) : formatLocalTime(m);
    const btnTxt = isFin ? "📋 View Result" : "🔮 Predict Winner";
    return `<div class="card">
      <div class="card-top">${m.league || m.format || "Cricket"}</div>
      <div class="card-title">${m.team1} vs ${m.team2}</div>
      <div class="card-info">🏟️ ${m.venue || "Venue TBA"}</div>
      <div class="card-info">Format: ${m.format || "T20"}</div>
      <div class="card-time">🕒 ${timeText}</div>
      <button class="predict-btn" onclick="openDetail(${idx})">${btnTxt}</button>
    </div>`;
  }).join("");
}

function openDetail(idx) {
  currentMatch = allTabs[currentTab][idx];
  const m = currentMatch;
  document.getElementById("d-title").innerText = `${m.team1} vs ${m.team2}`;
  document.getElementById("d-sub").innerText = `${m.format} • ${m.venue || "Venue TBA"} • ${formatLocalTime(m)}`;

  if (m.category === "finished") {
    clearState(String(m.id));
    document.getElementById("live-sections").style.display = "none";
    document.getElementById("finished-box").style.display = "block";
    document.getElementById("result-status-text").innerText = m.status || m.state || "Match Finished";
    document.getElementById("detail-modal").classList.add("open");
    return;
  }

  document.getElementById("live-sections").style.display = "block";
  document.getElementById("finished-box").style.display = "none";

  const fmt = getMatchFmt(m);
  let st = loadState(String(m.id));
  currentPred = m.auto_prediction;

  const twSel = document.getElementById("in-toss-winner");
  twSel.innerHTML = `<option value="${m.team1}">${m.team1}</option><option value="${m.team2}">${m.team2}</option>`;
  if (st.tossWinner) {
    twSel.value = st.tossWinner;
    document.getElementById("in-toss-decision").value = st.tossDecision || "bat";
  }

  const fbSel = document.getElementById("sel-first-bat");
  fbSel.innerHTML = `<option value="${m.team1}">${m.team1}</option><option value="${m.team2}">${m.team2}</option>`;
  let firstBat = st.firstBat || (currentPred && currentPred.first_innings_batting_team) || m.team1;
  fbSel.value = firstBat;

  document.getElementById("first-team-lbl").innerText = firstBat;
  document.getElementById("in-target").value = st.target || "";

  let innings = st.target ? "2nd" : (st.innings || "1st");
  document.getElementById("in-innings").value = innings;
  populateOversSelect(fmt, innings, 0);

  renderPreMatchPrediction(currentPred);
  renderFirstCard(currentPred.score_projection ? currentPred.score_projection.overs_forecast : {}, firstBat, st);

  document.getElementById("wp-mode-badge").style.display = "none";
  document.getElementById("auto-live-banner").classList.remove("active");

  if (st.target) {
    showSecondCard(true);
    restoreSecondInnings(st, fmt);
  } else {
    showSecondCard(false);
    restoreFirstInnings(st, fmt);
  }

  document.getElementById("detail-modal").classList.add("open");
}

function showSecondCard(show) {
  document.getElementById("second-innings-card").style.display = show ? "block" : "none";
  document.getElementById("chase-dashboard").classList.toggle("active", show);
}

function restoreFirstInnings(st, fmt) {
  const keys = Object.keys(st.firstInnings || {});
  if (keys.length) {
    let latest = null;
    keys.forEach(k => {
      const num = parseFloat(k);
      if (!latest || num > latest.num) latest = { num, k, runs: st.firstInnings[k].runs, wkts: st.firstInnings[k].wkts };
    });
    document.getElementById("in-innings").value = "1st";
    populateOversSelect(fmt, "1st", latest.num);
    document.getElementById("in-overs-select").value = String(latest.num);
    document.getElementById("in-runs").value = latest.runs;
    document.getElementById("in-wickets").value = latest.wk
