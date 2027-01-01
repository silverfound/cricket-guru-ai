"""Build leakage-safe team-level historical batting/bowling features vs pace and spin.

Current-match player performances are aggregated only after each match date has
been frozen. Every row receives statistics from strictly earlier dates, scoped
by format and gender. Unknown/mixed bowling styles are not guessed as pace/spin.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

BATTER_PATH = Path("data/finalized/pace_spin_performance_v1/batter_vs_pace_spin_match_v1.csv")
BOWLER_PATH = Path("data/finalized/pace_spin_performance_v1/bowler_pace_spin_match_v1.csv")
STYLES = ("PACE", "SPIN")


def _norm(value) -> str:
    return str(value or "").strip().casefold()


def _number(value) -> float:
    parsed = pd.to_numeric(value, errors="coerce")
    return 0.0 if pd.isna(parsed) else float(parsed)


def _format_key(value, scope: str) -> str:
    if str(scope).strip().upper() == "HUNDRED" or "100" in str(value).upper():
        return "100BALL"
    value = str(value).strip().upper()
    if "ODI" in value:
        return "ODI"
    if "T20" in value:
        return "T20"
    return value


def _match_key(row, scope: str):
    return (
        str(row["match_id"]).strip(),
        _norm(row["gender"]),
        _format_key(row["format"], scope),
    )


def _feature_names() -> list[str]:
    names = []
    for side in ("team1", "team2"):
        for style in ("pace", "spin"):
            names.extend([
                f"{side}_bat_sr_vs_{style}_before",
                f"{side}_bat_avg_vs_{style}_before",
                f"{side}_bat_matches_vs_{style}_before",
                f"{side}_bowl_economy_vs_{style}_before",
                f"{side}_bowl_avg_vs_{style}_before",
                f"{side}_bowl_strike_rate_vs_{style}_before",
                f"{side}_bowl_matches_vs_{style}_before",
            ])
    return names


TEAM_PACE_SPIN_FEATURES = _feature_names()


def build_team_pace_spin_history(
    matches: pd.DataFrame,
    batter_rows: pd.DataFrame,
    bowler_rows: pd.DataFrame,
    scope: str,
) -> pd.DataFrame:
    """Return match_id plus 28 strictly-prior team-vs-style features."""
    scope = scope.upper()
    if scope not in {"REGULAR", "HUNDRED"}:
        raise ValueError(f"Unsupported pace/spin scope: {scope}")

    match_required = {"match_id", "date", "gender", "format", "team1", "team2"}
    batter_required = {
        "match_id", "gender", "format", "scope", "opposition_team",
        "opposition_bowling_style", "balls_faced", "runs", "dismissals",
    }
    bowler_required = {
        "match_id", "gender", "format", "scope", "opposition_team",
        "bowling_style", "balls", "runs_conceded", "wickets",
    }
    for label, frame, required in (
        ("matches", matches, match_required),
        ("batter rows", batter_rows, batter_required),
        ("bowler rows", bowler_rows, bowler_required),
    ):
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ValueError(f"{label}: missing columns {missing}")

    out = matches[["match_id", "date", "gender", "format", "team1", "team2"]].copy()
    out["_pace_key"] = out.apply(lambda r: _match_key(r, scope), axis=1)
    out["_pace_date"] = pd.to_datetime(out["date"], errors="coerce").dt.normalize()
    if out["_pace_date"].isna().any():
        raise ValueError("Pace/spin history: invalid match date.")
    if out["_pace_key"].duplicated().any():
        raise ValueError("Pace/spin history: duplicate match identity key.")

    match_lookup = {
        row["_pace_key"]: (str(row["team1"]), str(row["team2"]))
        for _, row in out.iterrows()
    }
    # Per match/team/style aggregates. Current-match values are never used as
    # features for that same match; they only update the history after the day.
    batting = defaultdict(lambda: {"runs": 0.0, "balls": 0.0, "dismissals": 0.0})
    bowling = defaultdict(lambda: {"runs": 0.0, "balls": 0.0, "wickets": 0.0})
    unmatched_batter = 0
    unmatched_bowler = 0

    def assign_team(row, rows_scope: str):
        key = _match_key(row, rows_scope)
        teams = match_lookup.get(key)
        if teams is None:
            return key, None
        opposition = _norm(row["opposition_team"])
        if opposition == _norm(teams[0]):
            return key, teams[1]
        if opposition == _norm(teams[1]):
            return key, teams[0]
        return key, None

    for _, row in batter_rows.loc[
        batter_rows["scope"].astype(str).str.upper().eq(scope)
    ].iterrows():
        key, batting_team = assign_team(row, scope)
        style = str(row["opposition_bowling_style"]).strip().upper()
        if batting_team is None:
            unmatched_batter += 1
            continue
        if style not in STYLES:
            continue
        stat = batting[(key, _norm(batting_team), style)]
        stat["runs"] += _number(row["runs"])
        stat["balls"] += _number(row["balls_faced"])
        stat["dismissals"] += _number(row["dismissals"])

    for _, row in bowler_rows.loc[
        bowler_rows["scope"].astype(str).str.upper().eq(scope)
    ].iterrows():
        key, bowling_team = assign_team(row, scope)
        style = str(row["bowling_style"]).strip().upper()
        if bowling_team is None:
            unmatched_bowler += 1
            continue
        if style not in STYLES:
            continue
        stat = bowling[(key, _norm(bowling_team), style)]
        stat["runs"] += _number(row["runs_conceded"])
        stat["balls"] += _number(row["balls"])
        stat["wickets"] += _number(row["wickets"])

    bat_history = defaultdict(lambda: {"runs": 0.0, "balls": 0.0, "dismissals": 0.0, "matches": 0})
    bowl_history = defaultdict(lambda: {"runs": 0.0, "balls": 0.0, "wickets": 0.0, "matches": 0})
    feature_rows = []
    bpo_by_format = {"100BALL": 5.0, "ODI": 6.0, "T20": 6.0}

    for day, day_rows in out.groupby("_pace_date", sort=True):
        # Freeze every same-day feature before updating any team's history.
        for _, row in day_rows.iterrows():
            values = {"match_id": row["match_id"]}
            fmt = row["_pace_key"][2]
            gender = _norm(row["gender"])
            for side in ("team1", "team2"):
                team = _norm(row[side])
                for style in STYLES:
                    key = (fmt, gender, team, style)
                    bat = bat_history[key]
                    bowl = bowl_history[key]
                    suffix = style.lower()
                    values[f"{side}_bat_sr_vs_{suffix}_before"] = (
                        100.0 * bat["runs"] / bat["balls"] if bat["balls"] else np.nan
                    )
                    values[f"{side}_bat_avg_vs_{suffix}_before"] = (
                        bat["runs"] / bat["dismissals"] if bat["dismissals"] else np.nan
                    )
                    values[f"{side}_bat_matches_vs_{suffix}_before"] = bat["matches"]
                    values[f"{side}_bowl_economy_vs_{suffix}_before"] = (
                        bowl["runs"] / bowl["balls"] * bpo_by_format.get(fmt, 6.0)
                        if bowl["balls"] else np.nan
                    )
                    values[f"{side}_bowl_avg_vs_{suffix}_before"] = (
                        bowl["runs"] / bowl["wickets"] if bowl["wickets"] else np.nan
                    )
                    values[f"{side}_bowl_strike_rate_vs_{suffix}_before"] = (
                        bowl["balls"] / bowl["wickets"] if bowl["wickets"] else np.nan
                    )
                    values[f"{side}_bowl_matches_vs_{suffix}_before"] = bowl["matches"]
            feature_rows.append(values)

        # Only after all matches on this date are frozen do their outcomes update
        # the historical aggregates for later dates.
        for _, row in day_rows.iterrows():
            match_key = row["_pace_key"]
            fmt, gender = match_key[2], _norm(row["gender"])
            for side in ("team1", "team2"):
                team = _norm(row[side])
                for style in STYLES:
                    stat = batting.get((match_key, team, style))
                    if stat and stat["balls"] > 0:
                        hist = bat_history[(fmt, gender, team, style)]
                        for metric in ("runs", "balls", "dismissals"):
                            hist[metric] += stat[metric]
                        hist["matches"] += 1
                    stat = bowling.get((match_key, team, style))
                    if stat and stat["balls"] > 0:
                        hist = bowl_history[(fmt, gender, team, style)]
                        for metric in ("runs", "balls", "wickets"):
                            hist[metric] += stat[metric]
                        hist["matches"] += 1

    features = pd.DataFrame(feature_rows)
    if features["match_id"].duplicated().any():
        raise ValueError("Pace/spin feature output has duplicate match IDs.")
    if len(features) != len(matches):
        raise AssertionError("Pace/spin feature rows do not match input matches.")
    features = features[["match_id"] + TEAM_PACE_SPIN_FEATURES]
    features.attrs["audit"] = {
        "scope": scope,
        "matches": int(len(matches)),
        "batter_rows_unmatched_to_match_teams": int(unmatched_batter),
        "bowler_rows_unmatched_to_match_teams": int(unmatched_bowler),
        "strict_prior_date": True,
        "same_day_history_leakage": False,
        "gender_and_format_scoped": True,
    }
    return features


def add_team_pace_spin_history(matches: pd.DataFrame, dataset: str) -> pd.DataFrame:
    """Load finalized performance data and attach strict-prior team pace/spin form."""
    if not BATTER_PATH.is_file() or not BOWLER_PATH.is_file():
        raise FileNotFoundError(
            "Finalized pace/spin performance files are required for candidate training."
        )
    scope = "HUNDRED" if dataset == "hundred" else "REGULAR"
    batter = pd.read_csv(BATTER_PATH)
    bowler = pd.read_csv(BOWLER_PATH)
    features = build_team_pace_spin_history(matches, batter, bowler, scope)
    result = matches.merge(features, on="match_id", how="left", validate="one_to_one")
    if len(result) != len(matches):
        raise AssertionError("Pace/spin feature join changed the match row count.")
    return result
