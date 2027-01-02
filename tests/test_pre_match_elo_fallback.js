"use strict";
const assert = require("node:assert/strict");
require("../scripts/candidate_browser_runtime.js");

const resolve = globalThis.CricketGuruBrowserModel.resolvePreMatchPrediction;
assert.equal(typeof resolve, "function");

const indiaZimbabwe = {
  team1: "India",
  team2: "Zimbabwe",
  candidate_prediction: {
    winner_pre_toss: {
      available: false,
      reason: "Candidate did not beat the stronger chronological reference (Elo or prior baseline).",
      team1: "India",
      team2: "Zimbabwe",
      elo_team1_probability_pct: 88.4,
      holdout: { log_loss: 0.6681772378790204, elo_baseline_log_loss: 0.6623924097342021 }
    }
  }
};
const fallback = resolve(indiaZimbabwe);
assert.equal(fallback.available, true);
assert.equal(fallback.source, "elo_baseline");
assert.equal(fallback.team1_win_probability_pct, 88.4);
assert.equal(fallback.team2_win_probability_pct, 11.6);

const validatedCandidate = {
  team1: "India",
  team2: "Zimbabwe",
  candidate_prediction: {
    winner_pre_toss: {
      available: true,
      team1: "India",
      team2: "Zimbabwe",
      team1_win_probability_pct: 81,
      team2_win_probability_pct: 19
    }
  }
};
assert.equal(resolve(validatedCandidate).team1_win_probability_pct, 81);

const noValidatedElo = {
  team1: "India",
  team2: "Zimbabwe",
  candidate_prediction: {
    winner_pre_toss: {
      available: false,
      elo_team1_probability_pct: 88.4,
      holdout: { log_loss: 0.66, elo_baseline_log_loss: 0.67 }
    }
  }
};
assert.equal(resolve(noValidatedElo).available, false);

console.log("Pre-match Elo fallback tests passed.");
