"""Extract leakage-safe ODI/T20 checkpoint states from Cricsheet JSON.

The match-ready table is the allow-list and identity source. DLS/revised-target
and tied/super-over matches are excluded before any checkpoint rows are built.
Checkpoints use legal balls: ODI 10/20/30/40/50 overs; T20 6/10/15/20 overs.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.train_finalized_candidate import exclude_unsupported_results

REGULAR_MATCHES = Path("data/model_ready/regular/match_winner_model_ready_v4.csv")
DEFAULT_INPUT = Path("data/cricsheet")
DEFAULT_OUTPUT = Path("data/finalized/regular_checkpoint_states_final.csv")
DEFAULT_REPORT = Path("data/finalized/regular_checkpoint_states_coverage_v1.json")

class ScorecardMismatch(ValueError):
    """Cricsheet delivery total differs from the finalized scorecard."""


CHECKPOINTS = {
    "ODI": (60, 120, 180, 240, 300),
    "T20I": (36, 60, 90, 120),
    "T20_LEAGUE": (36, 60, 90, 120),
}
MAX_BALLS = {"ODI": 300, "T20I": 120, "T20_LEAGUE": 120}


def _norm(value) -> str:
    return str(value or "").strip().casefold()


def _safe_text(value, default="Unknown") -> str:
    if pd.isna(value):
        return default
    text = str(value).strip()
    return text if text else default


def normalize_match_id(value) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _team_side(team_name, team1, team2):
    key = _norm(team_name)
    if key == _norm(team1):
        return team1, team2
    if key == _norm(team2):
        return team2, team1
    raise ValueError(f"Cricsheet innings team {team_name!r} does not match {team1!r}/{team2!r}.")


def _innings_deliveries(innings_obj):
    deliveries = []
    for over in innings_obj.get("overs", []) or []:
        deliveries.extend(over.get("deliveries", []) or [])
    return deliveries


def extract_match_checkpoint_rows(metadata: dict, raw_match: dict) -> list[dict]:
    category = str(metadata["category"]).strip().upper()
    if category not in CHECKPOINTS:
        return []
    max_balls = MAX_BALLS[category]
    checkpoints = set(CHECKPOINTS[category])
    info = raw_match.get("info", {}) or {}
    raw_match_type = str(info.get("match_type") or "").upper()
    expected_match_types = {"ODI"} if category == "ODI" else {"T20"}
    # Cricsheet distinguishes international T20s as IT20 in current JSON,
    # while some historical files use T20. Domestic leagues remain T20 only.
    if category == "T20I":
        expected_match_types.add("IT20")
    if raw_match_type and raw_match_type not in expected_match_types:
        raise ValueError(
            f"Raw match type {raw_match_type} does not match {category}; "
            f"expected one of {sorted(expected_match_types)}."
        )
    raw_gender = _norm(info.get("gender"))
    if raw_gender and raw_gender != _norm(metadata["gender"]):
        raise ValueError("Raw match gender does not match finalized match identity.")
    raw_teams = {_norm(x) for x in info.get("teams", [])}
    if raw_teams and raw_teams != {_norm(metadata["team1"]), _norm(metadata["team2"])}:
        raise ValueError("Raw Cricsheet teams do not match finalized match identity.")
    raw_team_type = _norm(info.get("team_type"))
    if raw_team_type:
        if category in {"ODI", "T20I"} and raw_team_type != "international":
            raise ValueError(f"Raw team_type {raw_team_type} is not valid for {category}.")
        if category == "T20_LEAGUE" and raw_team_type == "international":
            raise ValueError("International T20 match cannot enter the verified league dataset.")
    outcome = info.get("outcome", {}) or {}
    outcome_method = _norm(outcome.get("method"))
    if any(token in outcome_method for token in ("duckworth", "lewis", "d/l", "dls", "super over", "bowl out")):
        return []
    innings_list = raw_match.get("innings", []) or []
    if len(innings_list) == 2:
        revised_target = innings_list[1].get("target")
        if isinstance(revised_target, dict):
            revised_runs = pd.to_numeric(revised_target.get("runs"), errors="coerce")
            revised_overs = pd.to_numeric(revised_target.get("overs"), errors="coerce")
            raw_first_total = sum(
                int((delivery.get("runs", {}) or {}).get("total", 0) or 0)
                for delivery in _innings_deliveries(innings_list[0])
            ) + int((innings_list[0].get("penalty_runs", {}) or {}).get("pre", 0) or 0) + int((innings_list[0].get("penalty_runs", {}) or {}).get("post", 0) or 0)
            if pd.notna(revised_runs) and pd.notna(revised_overs):
                if int(revised_runs) != raw_first_total + 1 or float(revised_overs) != float(max_balls / 6):
                    return []
    if len(innings_list) != 2 or any(bool(x.get("super_over")) for x in innings_list):
        return []

    team1, team2 = str(metadata["team1"]), str(metadata["team2"])
    winner = str(metadata["winner"])
    if winner not in (team1, team2):
        raise ValueError(f"Invalid winner/team identity for match {metadata['match_id']}.")
    innings_results = []

    for innings_number, innings_obj in enumerate(innings_list, start=1):
        batting_team, bowling_team = _team_side(innings_obj.get("team"), team1, team2)
        penalty_runs = innings_obj.get("penalty_runs", {}) or {}
        pre_penalty = int(penalty_runs.get("pre", 0) or 0)
        post_penalty = int(penalty_runs.get("post", 0) or 0)
        if pre_penalty < 0 or post_penalty < 0:
            raise ValueError(f"Negative penalty runs in match {metadata['match_id']} innings {innings_number}.")
        legal_balls = 0
        # Pre-innings penalties are already on the score at every checkpoint.
        score = pre_penalty
        wickets = 0
        states = []
        for delivery in _innings_deliveries(innings_obj):
            runs = delivery.get("runs", {}) or {}
            extras = delivery.get("extras", {}) or {}
            score += int(runs.get("total", 0) or 0)
            for wicket in delivery.get("wickets", []) or []:
                kind = _norm(wicket.get("kind"))
                if kind != "retired hurt":
                    wickets += 1
            is_legal = "wides" not in extras and "noballs" not in extras
            if is_legal:
                legal_balls += 1
                if legal_balls in checkpoints:
                    states.append({
                        "checkpoint_balls": legal_balls,
                        "score": score,
                        "wickets": wickets,
                    })
            if wickets >= 10 or legal_balls >= max_balls:
                break
        innings_results.append({
            "batting_team": batting_team,
            "bowling_team": bowling_team,
            # Post-innings penalties affect the final total/target, not earlier checkpoint scores.
            "final_score": score + post_penalty,
            "final_wickets": wickets,
            "legal_balls": legal_balls,
            "states": states,
        })

    if len(innings_results) != 2:
        return []
    first_result, second_result = innings_results
    # Incomplete/shortened innings are not ordinary regulation-format states.
    if first_result["legal_balls"] < max_balls and first_result["final_wickets"] < 10:
        return []
    chase_target = first_result["final_score"] + 1
    second_completed = (
        second_result["final_score"] >= chase_target
        or second_result["final_wickets"] >= 10
        or second_result["legal_balls"] >= max_balls
    )
    if not second_completed:
        return []
    # Verify the raw delivery reconstruction against the finalized scorecard.
    for index, expected_column in enumerate(("first_innings_runs", "second_innings_runs")):
        expected_score = pd.to_numeric(metadata.get(expected_column), errors="coerce")
        if pd.notna(expected_score) and int(expected_score) != innings_results[index]["final_score"]:
            raise ScorecardMismatch(
                f"Scorecard mismatch for match {metadata['match_id']} innings {index + 1}: "
                f"Cricsheet={innings_results[index]['final_score']} "
                f"finalized={int(expected_score)}"
            )
    if "team1_batted_first" in metadata and pd.notna(metadata["team1_batted_first"]):
        first_value = metadata["team1_batted_first"]
        if str(first_value).strip().lower() in {"true", "false"}:
            first_flag = str(first_value).strip().lower() == "true"
        else:
            numeric_flag = pd.to_numeric(first_value, errors="coerce")
            first_flag = (
                float(numeric_flag) == 1.0
                if pd.notna(numeric_flag)
                else str(first_value).strip().lower() in {"yes", "y"}
            )
        expected_first_batting_team = team1 if first_flag else team2
        if _norm(innings_results[0]["batting_team"]) != _norm(expected_first_batting_team):
            raise ValueError(
                f"First-innings batting team mismatch for match {metadata['match_id']}."
            )
    raw_winner = info.get("outcome", {}).get("winner")
    if raw_winner and _norm(raw_winner) != _norm(winner):
        raise ValueError(f"Winner mismatch between Cricsheet and finalized data for {metadata['match_id']}.")

    first_innings_total = innings_results[0]["final_score"]
    rows = []
    for innings_number, result in enumerate(innings_results, start=1):
        target = first_innings_total + 1 if innings_number == 2 else None
        for state in result["states"]:
            balls = int(state["checkpoint_balls"])
            current_score = int(state["score"])
            rows.append({
                "match_id": normalize_match_id(metadata["match_id"]),
                "date": str(metadata["date"]),
                # Category values keep ODI, T20I and verified leagues separate.
                "format": category,
                "gender": str(metadata["gender"]).strip().lower(),
                "venue": _safe_text(metadata.get("venue")),
                "competition": _safe_text(metadata.get("competition")),
                "event_name": _safe_text(metadata.get("event_name")),
                "innings": innings_number,
                "batting_team": result["batting_team"],
                "bowling_team": result["bowling_team"],
                "checkpoint_balls": balls,
                "score": current_score,
                "wickets": int(state["wickets"]),
                "balls_remaining": max(0, max_balls - balls),
                "run_rate": round(current_score / (balls / 6.0), 6) if balls else 0.0,
                "target": target,
                "runs_to_target": (target - current_score) if target is not None else None,
                "innings_final_score": int(result["final_score"]),
                "innings_final_wickets": int(result["final_wickets"]),
                "future_runs": max(0, int(result["final_score"]) - current_score),
                "future_wickets": max(0, int(result["final_wickets"]) - int(state["wickets"])),
                "batting_team_won": int(winner == result["batting_team"]),
            })
    return rows


def build_checkpoint_dataset(matches_path: Path, input_dir: Path, output_path: Path, report_path: Path):
    matches = pd.read_csv(matches_path)
    matches, excluded = exclude_unsupported_results(matches)
    required = {
        "match_id", "date", "category", "gender", "venue", "competition",
        "event_name", "team1", "team2", "winner",
    }
    missing = sorted(required - set(matches.columns))
    if missing:
        raise ValueError(f"Match-ready allow-list missing columns: {missing}")
    matches = matches.loc[matches["category"].astype(str).str.upper().isin(CHECKPOINTS)].copy()
    for column in ("match_id", "date", "gender", "team1", "team2", "winner"):
        if matches[column].isna().any() or matches[column].astype("string").str.strip().eq("").any():
            raise ValueError(f"Match-ready allow-list has missing {column} identity.")
    matches["category"] = matches["category"].astype(str).str.upper()
    matches["gender"] = matches["gender"].astype(str).str.strip().str.lower()
    if not matches["gender"].isin(["male", "female"]).all():
        raise ValueError("Only explicitly identified male/female matches are supported.")
    if matches["team1"].eq(matches["team2"]).any():
        raise ValueError("Match-ready allow-list contains identical team1/team2.")
    if not (matches["winner"].eq(matches["team1"]) | matches["winner"].eq(matches["team2"])).all():
        raise ValueError("Match-ready allow-list contains a winner outside the two teams.")
    matches["venue"] = matches["venue"].map(_safe_text)
    matches["competition"] = matches["competition"].map(_safe_text)
    matches["event_name"] = matches["event_name"].map(_safe_text)
    if pd.to_datetime(matches["date"], errors="coerce").isna().any():
        raise ValueError("Match-ready allow-list contains invalid dates.")
    if matches.empty:
        raise ValueError("No ODI/T20I/T20_LEAGUE matches remain in the allow-list.")
    matches["match_id"] = matches["match_id"].map(normalize_match_id)
    if matches["match_id"].duplicated().any():
        raise ValueError("Match-ready allow-list has duplicate match IDs.")

    raw_files = {}
    for file_path in input_dir.rglob("*.json"):
        key = normalize_match_id(file_path.stem)
        if key in raw_files:
            raise ValueError(f"Duplicate Cricsheet JSON filename for match {key}.")
        raw_files[key] = file_path

    rows = []
    missing_json = []
    skipped = Counter()
    scorecard_mismatch_samples = []
    for _, row in matches.iterrows():
        match_id = normalize_match_id(row["match_id"])
        raw_path = raw_files.get(match_id)
        if raw_path is None:
            missing_json.append(match_id)
            continue
        try:
            raw_match = json.loads(raw_path.read_text(encoding="utf-8"))
            match_rows = extract_match_checkpoint_rows(row.to_dict(), raw_match)
        except ScorecardMismatch as exc:
            skipped["scorecard_mismatch"] += 1
            if len(scorecard_mismatch_samples) < 20:
                scorecard_mismatch_samples.append({"match_id": match_id, "reason": str(exc)})
            continue
        except Exception as exc:
            raise ValueError(f"Failed checkpoint extraction for match {match_id}: {exc}") from exc
        if not match_rows:
            skipped["no_supported_two_innings_checkpoint_states"] += 1
            continue
        rows.extend(match_rows)

    if missing_json:
        raise FileNotFoundError(
            f"{len(missing_json)} allow-listed matches have no Cricsheet JSON; "
            f"sample={missing_json[:12]}"
        )
    mismatch_fraction = skipped["scorecard_mismatch"] / max(1, len(matches))
    if mismatch_fraction > 0.05:
        raise ValueError(
            f"Too many scorecard mismatches for safe checkpoint training: "
            f"{skipped['scorecard_mismatch']}/{len(matches)} ({mismatch_fraction:.1%})."
        )
    if not rows:
        raise ValueError("No regular checkpoint states were generated.")

    result = pd.DataFrame(rows)
    if result.duplicated(["match_id", "innings", "checkpoint_balls"]).any():
        raise ValueError("Generated duplicate match/innings/checkpoint rows.")
    for fmt, expected in CHECKPOINTS.items():
        expected = set(expected)
        subset = result.loc[result["format"].eq(fmt)]
        actual = set(subset["checkpoint_balls"].astype(int))
        if subset.empty or not expected.issubset(actual):
            raise ValueError(
                f"{fmt} checkpoint coverage incomplete; expected={sorted(expected)} "
                f"actual={sorted(actual)}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False)
    report = {
        "source": str(matches_path),
        "input_dir": str(input_dir),
        "match_allowlist_rows": int(len(matches)),
        "matches_with_checkpoint_rows": int(result["match_id"].nunique()),
        "checkpoint_rows": int(len(result)),
        "excluded_unsupported_results": excluded,
        "skipped": dict(skipped),
        "scorecard_mismatch_samples": scorecard_mismatch_samples,
        "missing_json": 0,
        "formats": {},
        "gender_counts": result.groupby("gender")["match_id"].nunique().to_dict(),
        "legal_ball_checkpoints": {
            "ODI": [60, 120, 180, 240, 300],
            "T20I": [36, 60, 90, 120],
            "T20_LEAGUE": [36, 60, 90, 120],
        },
        "same_match_date_partitioning_required": True,
        "dls_and_tied_super_over_matches_excluded": True,
    }
    for fmt in CHECKPOINTS:
        subset = result.loc[result["format"].eq(fmt)]
        report["formats"][fmt] = {
            "matches": int(subset["match_id"].nunique()),
            "rows": int(len(subset)),
            "checkpoints": subset["checkpoint_balls"].value_counts().sort_index().to_dict(),
            "innings": subset["innings"].value_counts().sort_index().to_dict(),
        }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        f"REGULAR CHECKPOINT DATA READY: matches={result['match_id'].nunique()}; "
        f"states={len(result)}; formats={result['format'].nunique()}"
    )
    print(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matches-csv", type=Path, default=REGULAR_MATCHES)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    build_checkpoint_dataset(args.matches_csv, args.input_dir, args.output, args.report)


if __name__ == "__main__":
    main()
