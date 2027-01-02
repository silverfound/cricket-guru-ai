const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const html = fs.readFileSync("index.html", "utf8");
const match = html.match(/function finalMatchProbabilities\(team1,team2,result\)\{[\s\S]*?\n\}/);
assert.ok(match, "finalMatchProbabilities helper must exist in the dashboard");
const context = {};
vm.runInNewContext(match[0] + "\nthis.finalMatchProbabilities = finalMatchProbabilities;", context);
const probabilities = (team1, team2, result) =>
  JSON.parse(JSON.stringify(context.finalMatchProbabilities(team1, team2, result)));

assert.deepEqual(probabilities("Sydney Thunder", "Perth Scorchers", { winner: "Sydney Thunder" }), {
  available: true, team1: "Sydney Thunder", team2: "Perth Scorchers",
  team1_win_probability_pct: 100, team2_win_probability_pct: 0, confidence: "Final result"
});
assert.deepEqual(probabilities("Sydney Thunder", "Perth Scorchers", { winner: "Perth Scorchers" }), {
  available: true, team1: "Sydney Thunder", team2: "Perth Scorchers",
  team1_win_probability_pct: 0, team2_win_probability_pct: 100, confidence: "Final result"
});
assert.deepEqual(probabilities("Sydney Thunder", "Perth Scorchers", { winner: "Match tied" }), {
  available: true, team1: "Sydney Thunder", team2: "Perth Scorchers",
  team1_win_probability_pct: 50, team2_win_probability_pct: 50,
  confidence: "Final result · Super Over not confirmed"
});
assert.deepEqual(probabilities("Sydney Thunder", "Perth Scorchers", { isTie: true, winner: "Tie" }).team1_win_probability_pct, 50);
assert.equal(probabilities("Sydney Thunder", "Perth Scorchers", null), null);
assert.equal(probabilities("Sydney Thunder", "Perth Scorchers", { winner: "Unknown" }), null);

assert.ok(html.includes("finalResultHTML(s,m)"), "completed matches must render the final result panel");
assert.match(html, /inn===2&&s\.matchResult&&latest&&b===latest\.balls/);
assert.match(html, /Model win chance/);

assert.ok(html.includes('id="match-flow"'), "match detail must include lifecycle progress tracker");
assert.ok(html.includes('stageNames=["Pre-match","Post-toss","Innings forecast","Target chase","Final result"]'), "stage tracker must preserve the intended match flow");
assert.ok(html.includes('if(s.browserScenario)html+=renderManualCheckpointInput(m,s,inn)'), "manual actual-score backfill must remain available after the final result");
assert.ok(html.includes('id="cp-innings"'), "manual actual-score entry must support backfilling either innings");
assert.ok(html.includes('s.checkpoints[manualInn][key]={score,wickets,locked:true,manual:true,source:"manual"}'), "manual entry must be stored as an actual score with a separate source");
assert.ok(html.includes("function saveSnapshotForecasts"), "every valid live snapshot must update future checkpoint forecasts");
assert.ok(html.includes("s.snapshotHistory.push(snapshot)"), "automatic snapshots must be retained as prediction history");
assert.ok(html.includes("if(!existing.original)existing.original=Object.assign({},forecast)"), "the first forecast for each checkpoint must remain immutable");
assert.ok(html.includes("existing.latest=Object.assign({},forecast)"), "later snapshots must refresh future checkpoint forecasts");
assert.ok(html.includes("inferCheckpoint(bundle,m.candidate_browser_context,s.browserScenario,inn,balls,score,wickets,targetValue)"), "inference must use the exact available Cricbuzz snapshot, not only fixed checkpoints");
assert.ok(html.includes("function renderCurrentSituation"), "the current match situation card must be rendered");
assert.ok(html.includes("Original forecast</th><th>Latest forecast</th><th>Actual score</th>"), "forecast history must compare original, latest and actual checkpoint scores");
assert.ok(html.includes('<div class="prediction-overview">'), "pre-match, post-toss and current-situation cards must be grouped together");
assert.ok(!html.includes("const checkpoint=checkpoints(m).find(value=>value===balls);if(!checkpoint)return"), "automatic prediction must not reject non-checkpoint snapshots");
assert.ok(!html.includes("finished.forEach(id=>delete states[id])"), "completed matches must retain forecast history for review");
assert.ok(html.includes("Review forecast accuracy"), "finished match cards must open the saved prediction history");
assert.ok(html.includes("checkpoint history are saved locally"), "the UI must explain that checkpoint history is retained locally");
assert.ok(!html.includes("delete states[matchId]"), "refreshing match data must not erase saved original forecasts or actual checkpoint history");
assert.ok(html.includes("prediction history preserved"), "refresh action must preserve existing prediction history");
assert.ok(html.includes('m.category==="finished"?"Completed · history retained"'), "finished match history must not be reset by refresh");
assert.ok(html.includes("function renderCheckpointHistoryTable"), "checkpoint history must be reusable for each innings");
assert.ok(html.includes('Number(x.innings)===2?renderCheckpointHistoryTable(m,s,1):""'), "the chase view must retain first-innings forecast accuracy history");
assert.ok(html.includes("s.firstInningsFinalBalls=firstBalls"), "the completed first-innings length must identify checkpoints that were never reached");
assert.ok(html.includes("saveSnapshotForecasts(m,s,manualInn,balls,score,wickets,result)"), "manual fallback checkpoints must feed future forecasts without replacing an existing original");
assert.ok(html.includes("original.projected_wickets"), "forecast accuracy must compare estimated wickets as well as runs");
assert.ok(html.includes("manualBackfill=(currentSnapshot&&Number(currentSnapshot.innings)===manualInn&&Number(currentSnapshot.balls)>balls)"), "backfilling an older actual score must not replace the latest forecast");
console.log("Dashboard final-result and match lifecycle regression tests passed.");

