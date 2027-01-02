"""Check browser LightGBM evaluator against the canonical Python runtime."""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from candidate_runtime import build_browser_feature_context, predict_checkpoint, predict_match


def main() -> None:
    payload = {
        "team1": "India", "team2": "Australia", "category": "T20_LEAGUE",
        "gender": "male", "format_type": "T20",
        "venue": "Melbourne Cricket Ground, Melbourne",
        "match_date": "2027-01-02", "competition": "Big Bash League",
        "event_name": "Big Bash League", "source_city": "Melbourne",
        "toss_winner": "Australia", "toss_decision": "field",
    }
    context = build_browser_feature_context(payload)
    assert context["chase_checkpoint_profile"]
    py_match = predict_match(payload)
    first_batting = context["scenarios"]["australia|bowl"]["first_innings_batting_team"]
    cp_payload = {
        **payload, "innings": 1, "first_innings_batting_team": first_batting,
        "batting_team": first_batting,
        "bowling_team": "Australia" if first_batting == "India" else "India",
        "checkpoint_balls": 36, "score": 52, "wickets": 2,
    }
    py_checkpoint = predict_checkpoint(cp_payload)
    live_cp_payload = {**cp_payload, "checkpoint_balls": 18, "score": 18, "wickets": 1}
    py_live_checkpoint = predict_checkpoint(live_cp_payload)
    chase_payload = {
        **cp_payload, "innings": 2, "batting_team": "Australia",
        "bowling_team": "India", "checkpoint_balls": 36,
        "score": 45, "wickets": 3, "target": 170,
    }
    py_chase = predict_checkpoint(chase_payload)
    live_chase_payload = {**chase_payload, "checkpoint_balls": 48, "score": 40, "wickets": 2}
    py_live_chase = predict_checkpoint(live_chase_payload)
    node_script = r"""
const fs = require('fs');
const zlib = require('zlib');
require('./scripts/candidate_browser_runtime.js');
const bundle = JSON.parse(zlib.gunzipSync(fs.readFileSync('data/candidate_browser_models.json.gz'), 'utf8'));
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const model = globalThis.CricketGuruBrowserModel;
const match = model.inferMatch(bundle, input.context, 'Australia', 'bowl');
const checkpoint = model.inferCheckpoint(bundle, input.context, match, 1, 36, 52, 2, null);
const liveCheckpoint = model.inferCheckpoint(bundle, input.context, match, 1, 18, 18, 1, null);
const chase = model.inferCheckpoint(bundle, input.context, match, 2, 36, 45, 3, 170);
const liveChase = model.inferCheckpoint(bundle, input.context, match, 2, 48, 40, 2, 170);
const chaseStart = model.inferChaseStart(bundle, input.context, match, 170);
if (!chaseStart || !Number.isFinite(chaseStart.projected_innings_total)) throw new Error('Second-innings start forecast missing');
process.stdout.write(JSON.stringify({match, checkpoint, liveCheckpoint, chase, liveChase, chaseStart}));
"""
    completed = subprocess.run(
        ["node", "-e", node_script],
        input=json.dumps({"context": context}, allow_nan=False),
        text=True, capture_output=True, check=True,
    )
    browser = json.loads(completed.stdout)
    js_match = browser["match"]
    js_checkpoint = browser["checkpoint"]
    js_live_checkpoint = browser["liveCheckpoint"]
    js_chase = browser["chase"]
    js_live_chase = browser["liveChase"]

    def close(actual, expected, label, tolerance=0.11):
        if actual is None or expected is None:
            if actual != expected:
                raise AssertionError(f"{label}: browser={actual}, Python={expected}")
        elif abs(float(actual) - float(expected)) > tolerance:
            raise AssertionError(f"{label}: browser={actual}, Python={expected}")

    close(js_match["winner"]["team1_win_probability_pct"],
          py_match["winner_post_toss"]["team1_win_probability_pct"], "post-toss probability")
    close(js_match["first_innings_score"]["projected_total"],
          py_match["first_innings_score"]["projected_total"], "first-innings total", tolerance=1.0)
    close(js_checkpoint["future_runs"], py_checkpoint["future_runs"], "checkpoint future runs", tolerance=1.0)
    close(js_checkpoint["future_wickets"], py_checkpoint["future_wickets"], "checkpoint future wickets")
    close(js_checkpoint["batting_team_win_probability_pct"],
          py_checkpoint["batting_team_win_probability_pct"], "checkpoint win probability", tolerance=0.5)
    close(js_live_checkpoint["future_runs"], py_live_checkpoint["future_runs"], "non-checkpoint future runs", tolerance=1.0)
    close(js_live_checkpoint["future_wickets"], py_live_checkpoint["future_wickets"], "non-checkpoint future wickets")
    close(js_live_checkpoint["batting_team_win_probability_pct"],
          py_live_checkpoint["batting_team_win_probability_pct"], "non-checkpoint win probability", tolerance=0.5)
    close(js_chase["future_runs"], py_chase["future_runs"], "chase future runs", tolerance=1.0)
    close(js_chase["future_wickets"], py_chase["future_wickets"], "chase future wickets")
    close(js_chase["batting_team_win_probability_pct"],
          py_chase["batting_team_win_probability_pct"], "chase win probability", tolerance=0.5)
    close(js_live_chase["future_runs"], py_live_chase["future_runs"], "non-checkpoint chase future runs", tolerance=1.0)
    close(js_live_chase["future_wickets"], py_live_chase["future_wickets"], "non-checkpoint chase future wickets")
    close(js_live_chase["batting_team_win_probability_pct"],
          py_live_chase["batting_team_win_probability_pct"], "non-checkpoint chase win probability", tolerance=1.5)
    print("Browser inference matches canonical Python trained-model predictions, including arbitrary live positions.")


if __name__ == "__main__":
    main()
