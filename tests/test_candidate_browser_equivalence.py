"""Check browser LightGBM evaluator against the canonical Python runtime."""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
from pathlib import Path

from candidate_runtime import build_browser_feature_context, predict_checkpoint, predict_match

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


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
    py_match = predict_match(payload)
    first_batting = context["scenarios"]["australia|bowl"]["first_innings_batting_team"]
    cp_payload = {
        **payload, "innings": 1, "first_innings_batting_team": first_batting,
        "batting_team": first_batting,
        "bowling_team": "Australia" if first_batting == "India" else "India",
        "checkpoint_balls": 36, "score": 52, "wickets": 2,
    }
    py_checkpoint = predict_checkpoint(cp_payload)
    bundle_path = ROOT / "data" / "candidate_browser_models.json.gz"
    with gzip.open(bundle_path, "rt", encoding="utf-8") as handle:
        bundle = json.load(handle)
    node_script = r"""
const fs = require('fs');
require('./scripts/candidate_browser_runtime.js');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const model = globalThis.CricketGuruBrowserModel;
const match = model.inferMatch(input.bundle, input.context, 'Australia', 'bowl');
const checkpoint = model.inferCheckpoint(input.bundle, input.context, match, 1, 36, 52, 2, null);
process.stdout.write(JSON.stringify({match, checkpoint}));
"""
    completed = subprocess.run(
        ["node", "-e", node_script],
        input=json.dumps({"bundle": bundle, "context": context}, allow_nan=False),
        text=True, capture_output=True, check=True,
    )
    browser = json.loads(completed.stdout)
    js_match = browser["match"]
    js_checkpoint = browser["checkpoint"]

    def close(actual, expected, label, tolerance=0.11):
        if actual is None or expected is None:
            if actual != expected:
                raise AssertionError(f"{label}: browser={actual}, Python={expected}")
        elif abs(float(actual) - float(expected)) > tolerance:
            raise AssertionError(f"{label}: browser={actual}, Python={expected}")

    close(js_match["winner"]["team1_win_probability_pct"],
          py_match["winner_post_toss"]["team1_win_probability_pct"], "post-toss probability")
    close(js_match["first_innings_score"]["projected_total"],
          py_match["first_innings_score"]["projected_total"], "first-innings total")
    close(js_checkpoint["future_runs"], py_checkpoint["future_runs"], "checkpoint future runs")
    close(js_checkpoint["future_wickets"], py_checkpoint["future_wickets"], "checkpoint future wickets")
    close(js_checkpoint["batting_team_win_probability_pct"],
          py_checkpoint["batting_team_win_probability_pct"], "checkpoint win probability")
    print("Browser inference matches canonical Python trained-model predictions.")


if __name__ == "__main__":
    main()
