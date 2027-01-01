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

    <div id="cricbuzz-match-data" class="section" style="display:none;"></div>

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
        <div class="section-title"><span>📊 Candidate Model Reliability</span></div>
        <div id="factor-list"></div>
      </div>

      <div class="section">
        <div class="section-title"><span>🎯 Score Forecast & Manual Checkpoints</span></div>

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
          <div class="live-input-title">⚡ Manual Checkpoint Input</div>
          <div class="auto-live-banner" id="auto-live-banner">Manual-only updates at supported checkpoints; no ball-by-ball predictions.</div>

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
let lastCandidateCheckpoint = null;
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
  const f = String(m.model_format || m.format || "T20").toUpperCase();
  if (m.model_category === "THE_HUNDRED" || f.includes("100") || f.includes("HUNDRED")) return "100BALL";
  if (m.model_category === "ODI" || f.includes("ODI") || f.includes("50")) return "ODI";
  return "T20";
}
function candidatePayload(m, firstBat, st) {
  const payload = {
    team1: m.team1, team2: m.team2,
    category: m.model_category, gender: m.model_gender,
    format_type: m.model_format, venue: m.venue,
    match_date: m.model_match_date,
    competition: m.competition || m.league || "UNMAPPED",
    event_name: m.event_name || m.title || "UNMAPPED",
    source_city: m.source_city || null,
    description: m.match_result || "",
    status: m.status || "", state: m.state || ""
  };
  if (firstBat) payload.first_innings_batting_team = firstBat;
  if (st && [m.team1, m.team2].includes(st.tossWinner) && ["bat", "bowl"].includes(st.tossDecision)) {
    payload.toss_winner = st.tossWinner;
    payload.toss_decision = st.tossDecision;
  }
  return payload;
}
async function postCandidate(path, payload) {
  const response = await fetch(API_BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Candidate prediction request failed.");
  return data;
}
function getCheckpointKeys(fmt) {
  if (fmt === "ODI") return ["10 overs","20 overs","30 overs","40 overs","50 overs"];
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
      ${m.current_score ? `<div class="card-info">🏏 ${m.current_score.batting_team || ""}: ${m.current_score.runs ?? 0}/${m.current_score.wickets ?? 0} (${m.current_score.overs ?? 0} ov)</div>` : ""}
      ${m.toss_winner ? `<div class="card-info">🪙 Toss: ${m.toss_winner} chose to ${m.toss_decision || "play"}</div>` : ""}
      <div class="card-time">🕒 ${timeText}</div>
      <button class="predict-btn" onclick="openDetail(${idx})">${btnTxt}</button>
    </div>`;
  }).join("");
}

function escapeMatchHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  }[ch]));
}

function renderCricbuzzMatchData(m) {
  const box = document.getElementById("cricbuzz-match-data");
  if (!box) return;
  const innings = Array.isArray(m.scorecards) ? m.scorecards : [];
  const commentary = Array.isArray(m.commentary) ? m.commentary.slice(0, 8) : [];
  const toss = m.toss_winner
    ? `<div class="card-info">🪙 Toss: ${escapeMatchHtml(m.toss_winner)} chose to ${escapeMatchHtml(m.toss_decision || "play")}</div>`
    : "";
  const scoreHtml = innings.map((inn, i) => {
    const batters = (inn.batters || []).map(p =>
      `<div class="card-info">${escapeMatchHtml(p.batName || p.name || "")}: ${escapeMatchHtml(p.runs ?? "")} (${escapeMatchHtml(p.balls ?? "")})</div>`
    ).join("");
    const bowlers = (inn.bowlers || []).map(p =>
      `<div class="card-info">${escapeMatchHtml(p.bowlName || p.name || "")}: ${escapeMatchHtml(p.wickets ?? "")}/${escapeMatchHtml(p.runs ?? "")} (${escapeMatchHtml(p.overs ?? "")} ov)</div>`
    ).join("");
    return `<div class="innings-card"><div class="innings-title">${escapeMatchHtml(inn.batting_team || `Innings ${i+1}`)} — ${escapeMatchHtml(inn.runs ?? 0)}/${escapeMatchHtml(inn.wickets ?? 0)} (${escapeMatchHtml(inn.overs ?? 0)} ov)</div><b>Batting</b>${batters || '<div class="card-info">Not available</div>'}<b>Bowling</b>${bowlers || '<div class="card-info">Not available</div>'}</div>`;
  }).join("");
  const commentaryHtml = commentary.length
    ? `<div class="innings-card"><div class="innings-title">Recent Ball-by-Ball Commentary</div>${commentary.map(c => `<div class="card-info">${escapeMatchHtml(c.over)} — ${escapeMatchHtml(c.text)}</div>`).join("")}</div>`
    : "";
  const result = m.match_result ? `<div class="card-info">Result: ${escapeMatchHtml(m.match_result)}</div>` : "";
  const live = m.current_score ? `<div class="card-info">Live: ${escapeMatchHtml(m.current_score.batting_team)} ${escapeMatchHtml(m.current_score.runs)}/${escapeMatchHtml(m.current_score.wickets)} (${escapeMatchHtml(m.current_score.overs)} ov) • RR ${escapeMatchHtml(m.current_score.run_rate ?? "-")}</div>` : "";
  box.innerHTML = `${toss}${result}${live}${scoreHtml}${commentaryHtml}`;
  box.style.display = (toss || result || live || scoreHtml || commentaryHtml) ? "block" : "none";
}

async function openDetail(idx) {
  currentMatch = allTabs[currentTab][idx];
  const m = currentMatch;
  document.getElementById("d-title").innerText = `${m.team1} vs ${m.team2}`;
  document.getElementById("d-sub").innerText = `${m.format} • ${m.venue || "Venue TBA"} • ${formatLocalTime(m)}`;
  renderCricbuzzMatchData(m);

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
  currentPred = m.candidate_prediction || null;
  lastCandidateCheckpoint = null;

  const twSel = document.getElementById("in-toss-winner");
  twSel.innerHTML = `<option value="${m.team1}">${m.team1}</option><option value="${m.team2}">${m.team2}</option>`;
  const apiTossWinner = m.toss_winner && [m.team1, m.team2].includes(m.toss_winner) ? m.toss_winner : "";
  const apiTossDecision = ["bat", "bowl"].includes(m.toss_decision) ? m.toss_decision : "bat";
  const actualTossWinner = st.tossWinner || apiTossWinner;
  const actualTossDecision = st.tossWinner ? (st.tossDecision || "bat") : apiTossDecision;
  if (actualTossWinner) {
    twSel.value = actualTossWinner;
    document.getElementById("in-toss-decision").value = actualTossDecision;
    if (!st.tossWinner) {
      st.tossWinner = actualTossWinner;
      st.tossDecision = actualTossDecision;
    }
  }

  const fbSel = document.getElementById("sel-first-bat");
  fbSel.innerHTML = `<option value="${m.team1}">${m.team1}</option><option value="${m.team2}">${m.team2}</option>`;
  const tossFirstBat = actualTossWinner
    ? (actualTossDecision === "bat" ? actualTossWinner : (norm(actualTossWinner) === norm(m.team1) ? m.team2 : m.team1))
    : m.team1;
  let firstBat = st.firstBat || tossFirstBat;
  if (actualTossWinner && !st.firstBat) st.firstBat = firstBat;
  saveState(String(m.id), st);
  fbSel.value = firstBat;

  document.getElementById("first-team-lbl").innerText = firstBat;
  document.getElementById("in-target").value = st.target || "";

  let innings = st.target ? "2nd" : (st.innings || "1st");
  document.getElementById("in-innings").value = innings;
  populateOversSelect(fmt, innings, 0);

  renderPreMatchPrediction(currentPred);
  renderFirstCard(currentPred && currentPred.first_innings_score, firstBat, st);
  try {
    const candidate = await postCandidate("/candidate/predict", candidatePayload(m, firstBat, st));
    currentPred = candidate;
    renderPreMatchPrediction(currentPred);
    renderFirstCard(currentPred.first_innings_score, firstBat, st);
  } catch (error) {
    document.getElementById("factor-list").innerText = error.message || "Candidate prediction unavailable.";
  }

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
    document.getElementById("in-wickets").value = latest.wkts;
    applyLiveScore(true);
  } else {
    setDefaultInputs(fmt);
  }
}

function restoreSecondInnings(st, fmt) {
  const keys = Object.keys(st.secondInnings || {});
  if (keys.length) {
    let latest = null;
    keys.forEach(k => {
      const num = parseFloat(k);
      if (!latest || num > latest.num) latest = { num, k, runs: st.secondInnings[k].runs, wkts: st.secondInnings[k].wkts };
    });
    document.getElementById("in-innings").value = "2nd";
    populateOversSelect(fmt, "2nd", latest.num);
    document.getElementById("in-overs-select").value = String(latest.num);
    document.getElementById("in-runs").value = latest.runs;
    document.getElementById("in-wickets").value = latest.wkts;
    document.getElementById("in-target").value = st.target;
    applyLiveScore(true);
  } else {
    document.getElementById("in-innings").value = "2nd";
    populateOversSelect(fmt, "2nd", 0);
    document.getElementById("in-overs-select").value = "0";
    document.getElementById("in-runs").value = 0;
    document.getElementById("in-wickets").value = 0;
    document.getElementById("in-target").value = st.target;
    applyLiveScore(true);
  }
}

function setDefaultInputs(fmt) {
  document.getElementById("in-innings").value = "1st";
  populateOversSelect(fmt, "1st", 6);
  document.getElementById("in-overs-select").value = fmt === "T20" ? "6" : (fmt === "ODI" ? "10" : "25");
  document.getElementById("in-runs").value = fmt === "T20" ? 50 : (fmt === "ODI" ? 60 : 40);
  document.getElementById("in-wickets").value = 1;
}

function renderFirstCard(scorePrediction, firstBat, st) {
  document.getElementById("first-team-lbl").innerText = firstBat;
  const grid = document.getElementById("first-forecast-grid");
  const available = scorePrediction && scorePrediction.available;
  const value = available ? scorePrediction.projected_total + " runs" : "Not available";
  const detail = available
    ? "Holdout MAE: " + (scorePrediction.holdout_mae ?? "n/a") + " • " + (scorePrediction.confidence || "low") + " confidence"
    : ((scorePrediction && scorePrediction.reason) || "No reliable first-innings score estimate.");
  const checkpoint = lastCandidateCheckpoint && lastCandidateCheckpoint.innings === 1
    ? `<div class="fc-item"><div class="fc-ov">Manual checkpoint</div><div class="fc-val">${lastCandidateCheckpoint.projected_innings_total}</div><div class="fc-lock">+${lastCandidateCheckpoint.future_runs} future runs</div></div>`
    : "";
  grid.innerHTML = `<div class="fc-item"><div class="fc-ov">Projected final total</div><div class="fc-val">${value}</div><div class="fc-lock">${detail}</div></div>${checkpoint}`;
}

function renderSecondCard(forecast, st) {
  const m = currentMatch;
  const firstBat = document.getElementById("sel-first-bat").value;
  const chasingTeam = norm(firstBat) === norm(m.team1) ? m.team2 : m.team1;
  document.getElementById("second-team-lbl").innerText = chasingTeam;
  const grid = document.getElementById("second-forecast-grid");
  if (lastCandidateCheckpoint && lastCandidateCheckpoint.innings === 2) {
    grid.innerHTML = `<div class="fc-item"><div class="fc-ov">Projected chase total</div><div class="fc-val">${lastCandidateCheckpoint.projected_innings_total}</div><div class="fc-lock">Future runs: ${lastCandidateCheckpoint.future_runs} • Future wickets: ${lastCandidateCheckpoint.future_wickets}</div></div>`;
  } else {
    grid.innerHTML = '<div class="fc-item"><div class="fc-ov">Manual checkpoint forecast</div><div class="fc-val">—</div><div class="fc-lock">Enter a supported checkpoint below.</div></div>';
  }
}

function selectCheckpoint(key, mode) {
  const num = parseFloat(key);
  const fmt = getMatchFmt(currentMatch);
  document.getElementById("in-innings").value = mode;
  populateOversSelect(fmt, mode, num);
  document.getElementById("in-overs-select").value = String(num);
  document.querySelectorAll(".fc-item").forEach(el => el.classList.remove("selected"));
}

function onInningsChange() {
  const fmt = getMatchFmt(currentMatch);
  const inn = document.getElementById("in-innings").value;
  populateOversSelect(fmt, inn, 0);
  if (inn === "2nd") {
    showSecondCard(true);
    document.getElementById("in-target").value = loadState(String(currentMatch.id)).target || "";
  }
}

function updateWinProbBar(t1, p1, t2, p2) {
  p1 = Number(p1); p2 = Number(p2);
  const n1 = document.getElementById("prob-t1-name");
  const n2 = document.getElementById("prob-t2-name");
  const v1 = document.getElementById("prob-t1-val");
  const v2 = document.getElementById("prob-t2-val");
  n1.innerText = t1; n2.innerText = t2;
  v1.innerText = p1 + "%"; v2.innerText = p2 + "%";
  if (p1 > p2) { n1.className = "team-lead"; v1.className = "team-lead"; n2.className = "team-trail"; v2.className = "team-trail"; }
  else if (p2 > p1) { n1.className = "team-trail"; v1.className = "team-trail"; n2.className = "team-lead"; v2.className = "team-lead"; }
  else { n1.className = ""; v1.className = ""; n2.className = ""; v2.className = ""; }
  document.getElementById("prob-bar-t1").style.width = p1 + "%";
  document.getElementById("prob-bar-t2").style.width = p2 + "%";
}

function fmtPct(val) {
  const n = Number(val) || 0;
  if (Math.abs(n) < 0.05) return "0%";
  return (n > 0 ? "+" : "") + n + "%";
}

function renderPreMatchPrediction(pred) {
  if (!pred) return;
  const m = currentMatch;
  const selectedPost = !!(pred.winner_post_toss && pred.winner_post_toss.available);
  const winner = selectedPost ? pred.winner_post_toss : pred.winner_pre_toss;
  const badge = document.getElementById("wp-mode-badge");
  if (winner && winner.available) {
    updateWinProbBar(m.team1, winner.team1_win_probability_pct, m.team2, winner.team2_win_probability_pct);
    badge.style.display = "inline-block";
    badge.innerText = selectedPost ? "Post-toss candidate"
      : pred.winner_post_toss ? "Pre-toss fallback" : "Pre-toss candidate";
    const elo1 = Number(winner.elo_team1_probability_pct);
    const elo2 = 100 - elo1;
    document.getElementById("factor-list").innerHTML =
      `<div class="base-step"><span>Candidate model</span><span><b>${winner.confidence || "low"} confidence</b></span></div>
      <div class="factor-card"><div class="factor-name">Elo ratings</div>
      <div class="factor-after">${m.team1}: ${winner.elo_team1_rating == null ? "n/a" : winner.elo_team1_rating} • ${m.team2}: ${winner.elo_team2_rating == null ? "n/a" : winner.elo_team2_rating}</div></div>
      <div class="factor-card"><div class="factor-name">Elo baseline probability</div>
      <div class="factor-after">${m.team1}: ${Number.isFinite(elo1) ? elo1.toFixed(1) : "n/a"}% • ${m.team2}: ${Number.isFinite(elo2) ? elo2.toFixed(1) : "n/a"}%</div></div>
      <div class="factor-card"><div class="factor-name">Chronological holdout</div>
      <div class="factor-after">Accuracy: ${winner.holdout && winner.holdout.accuracy != null ? (winner.holdout.accuracy * 100).toFixed(1) + "%" : "n/a"} • AUC: ${winner.holdout && winner.holdout.auc != null ? winner.holdout.auc.toFixed(3) : "n/a"} • Log loss: ${winner.holdout && winner.holdout.log_loss != null ? winner.holdout.log_loss.toFixed(3) : "n/a"}</div></div>`;
  } else if (winner && winner.elo_team1_probability_pct != null) {
    const elo1 = Number(winner.elo_team1_probability_pct);
    const elo2 = 100 - elo1;
    updateWinProbBar(m.team1, elo1, m.team2, elo2);
    badge.style.display = "inline-block";
    badge.innerText = "Elo baseline only";
    document.getElementById("factor-list").innerHTML =
      `<div class="factor-card"><div class="factor-name">Candidate model withheld</div>
      <div class="factor-after">${winner.reason || "The candidate did not beat the chronological Elo/prior baseline."}</div></div>
      <div class="factor-card"><div class="factor-name">Elo ratings</div>
      <div class="factor-after">${m.team1}: ${winner.elo_team1_rating == null ? "n/a" : winner.elo_team1_rating} • ${m.team2}: ${winner.elo_team2_rating == null ? "n/a" : winner.elo_team2_rating}</div></div>
      <div class="factor-card"><div class="factor-name">Elo baseline probability</div>
      <div class="factor-after">${elo1.toFixed(1)}% • ${elo2.toFixed(1)}%</div></div>`;
  } else {
    document.getElementById("prob-t1-name").innerText = m.team1;
    document.getElementById("prob-t2-name").innerText = m.team2;
    document.getElementById("prob-t1-val").innerText = "N/A";
    document.getElementById("prob-t2-val").innerText = "N/A";
    document.getElementById("prob-bar-t1").style.width = "50%";
    document.getElementById("prob-bar-t2").style.width = "50%";
    badge.style.display = "none";
    document.getElementById("factor-list").innerText =
      (winner && winner.reason) || pred.reason || "No reliable candidate winner prediction for this match.";
  }
}

async function applyToss() {
  if (!currentMatch) return;
  const m = currentMatch;
  const tw = document.getElementById("in-toss-winner").value;
  const td = document.getElementById("in-toss-decision").value;
  const fb = td === "bat" ? tw : (norm(tw) === norm(m.team1) ? m.team2 : m.team1);
  const st = loadState(String(m.id));
  st.tossWinner = tw; st.tossDecision = td; st.firstBat = fb;
  st.firstInnings = {}; st.secondInnings = {}; st.target = ""; st.innings = "1st";
  saveState(String(m.id), st);
  try {
    currentPred = await postCandidate("/candidate/predict", candidatePayload(m, fb, st));
    document.getElementById("sel-first-bat").value = fb;
    document.getElementById("first-team-lbl").innerText = fb;
    document.getElementById("in-target").value = "";
    populateOversSelect(getMatchFmt(m), "1st", 0);
    setDefaultInputs(getMatchFmt(m));
    showSecondCard(false);
    renderPreMatchPrediction(currentPred);
    renderFirstCard(currentPred.first_innings_score, fb, st);
  } catch (error) { alert(error.message || "Toss update failed"); }
}

async function changeFirstBat() {
  if (!currentMatch) return;
  const m = currentMatch;
  const fb = document.getElementById("sel-first-bat").value;
  const st = loadState(String(m.id));
  st.firstBat = fb; st.firstInnings = {}; st.secondInnings = {}; st.target = ""; st.innings = "1st";
  saveState(String(m.id), st);
  try {
    currentPred = await postCandidate("/candidate/predict", candidatePayload(m, fb, st));
    lastCandidateCheckpoint = null;
    document.getElementById("first-team-lbl").innerText = fb;
    document.getElementById("in-target").value = "";
    showSecondCard(false);
    renderPreMatchPrediction(currentPred);
    renderFirstCard(currentPred.first_innings_score, fb, st);
    setDefaultInputs(getMatchFmt(m));
  } catch (error) { alert(error.message || "First batting team update failed"); }
}

async function applyLiveScore(silent) {
  if (!currentMatch) return;
  const m = currentMatch;
  const fmt = getMatchFmt(m);
  const st = loadState(String(m.id));
  const firstBat = document.getElementById("sel-first-bat").value;
  const otherTeam = norm(firstBat) === norm(m.team1) ? m.team2 : m.team1;
  const innings = document.getElementById("in-innings").value === "2nd" ? 2 : 1;
  const checkpointValue = parseFloat(document.getElementById("in-overs-select").value || "0");
  const runs = parseInt(document.getElementById("in-runs").value || "0", 10);
  const wickets = parseInt(document.getElementById("in-wickets").value || "0", 10);
  const targetText = document.getElementById("in-target").value.trim();
  if (!checkpointValue || runs < 0 || wickets < 0 || wickets > 10) {
    if (!silent) alert("Supported checkpoint, score aur wickets enter karein.");
    return;
  }
  if (innings === 2 && (!targetText || parseInt(targetText, 10) <= 0)) {
    if (!silent) alert("2nd innings ke liye valid target zaroori hai.");
    return;
  }
  const checkpointBalls = fmt === "100BALL" ? checkpointValue : checkpointValue * 6;
  const battingTeam = innings === 1 ? firstBat : otherTeam;
  const bowlingTeam = innings === 1 ? otherTeam : firstBat;
  const cpKey = fmt === "100BALL" ? checkpointValue + " balls" : checkpointValue + " overs";
  if (innings === 1) st.firstInnings[cpKey] = { runs, wkts: wickets };
  else st.secondInnings[cpKey] = { runs, wkts: wickets };
  st.target = innings === 2 ? targetText : "";
  st.innings = innings === 2 ? "2nd" : "1st";
  saveState(String(m.id), st);
  const payload = Object.assign(candidatePayload(m, firstBat, st), {
    innings, batting_team: battingTeam, bowling_team: bowlingTeam,
    checkpoint_balls: checkpointBalls, score: runs, wickets,
    target: innings === 2 ? parseInt(targetText, 10) : null
  });
  try {
    const data = await postCandidate("/candidate/checkpoint", payload);
    if (!data.available) throw new Error(data.reason || "Is checkpoint ke liye candidate model available nahi.");
    lastCandidateCheckpoint = data;
    if (data.win_probability_available) {
      const battingProbability = Number(data.batting_team_win_probability_pct);
      const team1Probability = norm(battingTeam) === norm(m.team1) ? battingProbability : 100 - battingProbability;
      updateWinProbBar(m.team1, Number(team1Probability.toFixed(1)), m.team2, Number((100 - team1Probability).toFixed(1)));
      document.getElementById("wp-mode-badge").style.display = "inline-block";
      document.getElementById("wp-mode-badge").innerText = innings === 1 ? "Manual 1st-innings checkpoint" : "Manual chase checkpoint";
    } else {
      document.getElementById("prob-t1-val").innerText = "N/A";
      document.getElementById("prob-t2-val").innerText = "N/A";
      document.getElementById("factor-list").innerText = data.reason || "Win probability withheld: checkpoint holdout reliability is below threshold.";
      document.getElementById("wp-mode-badge").style.display = "none";
    }
    if (innings === 1) {
      showSecondCard(false);
      renderFirstCard(currentPred && currentPred.first_innings_score, firstBat, st);
    } else {
      showSecondCard(true);
      renderSecondCard(data, st);
      document.getElementById("ch-target").innerText = targetText;
      document.getElementById("ch-needed").innerText = Math.max(0, parseInt(targetText, 10) - runs);
      const ballsRemaining = (fmt === "ODI" ? 300 : fmt === "100BALL" ? 100 : 120) - checkpointBalls;
      const runsNeeded = Math.max(0, parseInt(targetText, 10) - runs);
      const oversRemaining = ballsRemaining / (fmt === "100BALL" ? 5 : 6);
      document.getElementById("ch-rrr").innerText = oversRemaining > 0 ? (runsNeeded / oversRemaining).toFixed(2) : "0.00";
      document.getElementById("ch-summary-line").innerText =
        `Batting win: ${data.batting_team_win_probability_pct}% • Future runs: ${data.future_runs} • Future wickets: ${data.future_wickets}`;
    }
  } catch (error) {
    if (!silent) alert(error.message || "Candidate checkpoint forecast failed");
  }
}

function resetLiveTracker() {
  if (!currentMatch) return;
  const m = currentMatch;
  const st = defaultState();
  saveState(String(m.id), st);
  lastCandidateCheckpoint = null;
  document.getElementById("in-target").value = "";
  document.getElementById("wp-mode-badge").style.display = "none";
  document.getElementById("auto-live-banner").classList.remove("active");
  document.getElementById("in-innings").value = "1st";
  setDefaultInputs(getMatchFmt(m));
  showSecondCard(false);
  if (currentPred) renderPreMatchPrediction(currentPred);
  renderFirstCard(currentPred && currentPred.first_innings_score, st.firstBat || document.getElementById("sel-first-bat").value || m.team1, st);
}

function closeDetail() {
  document.getElementById("detail-modal").classList.remove("open");
}

loadMatches();
</script>
</body>
</html>
"""
