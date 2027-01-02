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
assert.ok(html.includes('if(!s.matchResult)html+=renderManualCheckpointInput(m,s,inn)'), "manual score entry must stop after final result");
console.log("Dashboard final-result and match lifecycle regression tests passed.");

