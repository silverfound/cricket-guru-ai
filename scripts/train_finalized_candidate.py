"""Train isolated LightGBM candidates from finalized match-ready datasets.

The existing LightGBM engine and hyperparameters are preserved. The data split
uses chronological train/validation/test partitions so the holdout test set is
never used for early stopping. All outputs stay under artifacts/candidates/.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
from typing import Iterable
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_team_pace_spin_history import (
    TEAM_PACE_SPIN_FEATURES, add_team_pace_spin_history,
)

REGULAR_PATH = Path("data/model_ready/regular/match_winner_model_ready_v4.csv")
HUNDRED_PATH = Path("data/model_ready/hundred/hundred_match_model_ready_v2.csv")
OUTPUT_ROOT = Path("artifacts/candidates/finalized-lightgbm")

# Research quarantine: these six exported v4 history fields failed the strict
# prior-date reconstruction audit. Keep their names tagged for audit/reporting.
# toss_choice_win_pct_before is excluded from active model features immediately.
QUARANTINED_V4_HISTORY_FEATURES = (
    "h2h_team1_win_pct_before", "h2h_matches_before",
    "venue_first_innings_avg_before", "venue_second_innings_avg_before",
    "venue_matches_before", "toss_choice_win_pct_before",
    # These exported fields have no reproducible source builder in this repo.
    # Their strict-prior equivalents are generated below and used instead.
    "team1_bat_first_avg_before", "team1_bat_second_avg_before",
    "team2_bat_first_avg_before", "team2_bat_second_avg_before",
    "team1_bat_first_win_pct_before", "team1_bat_second_win_pct_before",
    "team2_bat_first_win_pct_before", "team2_bat_second_win_pct_before",
    "team1_venue_win_pct_before", "team2_venue_win_pct_before",
    "team1_prior_bowl_matches_before", "team1_prior_bowl_wickets_before",
    "team1_prior_team_bowling_avg_before",
    "team1_prior_team_bowling_economy_before",
    "team1_prior_team_bowling_strike_rate_before",
    "team2_prior_bowl_matches_before", "team2_prior_bowl_wickets_before",
    "team2_prior_team_bowling_avg_before",
    "team2_prior_team_bowling_economy_before",
    "team2_prior_team_bowling_strike_rate_before",
)

PRE_TOSS_FEATURES = [
    "format", "gender", "category", "event_category", "league_category",
    "competition", "event_name", "team1", "team2",
    "venue", "source_city", "team1_strength_before", "team2_strength_before",
    "team1_recent_form_5_before", "team2_recent_form_5_before",
    "h2h_team1_win_pct_before", "h2h_matches_before",
    "venue_first_innings_avg_before", "venue_second_innings_avg_before",
    "venue_matches_before", "team1_bat_first_avg_before",
    "team1_bat_second_avg_before", "team2_bat_first_avg_before",
    "team2_bat_second_avg_before", "team1_bat_first_win_pct_before",
    "team1_bat_second_win_pct_before", "team2_bat_first_win_pct_before",
    "team2_bat_second_win_pct_before", "team1_venue_win_pct_before",
    "team2_venue_win_pct_before", "team1_prior_bowl_matches_before",
    "team1_prior_bowl_wickets_before", "team1_prior_team_bowling_avg_before",
    "team1_prior_team_bowling_economy_before",
    "team1_prior_team_bowling_strike_rate_before",
    "team2_prior_bowl_matches_before", "team2_prior_bowl_wickets_before",
    "team2_prior_team_bowling_avg_before",
    "team2_prior_team_bowling_economy_before",
    "team2_prior_team_bowling_strike_rate_before",
    "venue_first_innings_avg_strict_before", "venue_second_innings_avg_strict_before",
    "venue_first_innings_avg_3m_strict_before", "venue_second_innings_avg_3m_strict_before",
    "venue_first_innings_avg_2y_strict_before", "venue_second_innings_avg_2y_strict_before",
    "venue_first_innings_avg_5y_strict_before", "venue_second_innings_avg_5y_strict_before",
    "venue_first_innings_avg_backoff_strict_before", "venue_second_innings_avg_backoff_strict_before",
    "venue_matches_strict_before", "venue_matches_3m_strict_before",
    "venue_matches_2y_strict_before", "venue_matches_5y_strict_before",
    "competition_first_innings_avg_strict_before", "competition_second_innings_avg_strict_before",
    "competition_matches_strict_before",
    "format_first_innings_avg_strict_before", "format_second_innings_avg_strict_before",
    "format_matches_strict_before",
    "team1_bat_first_avg_strict_before", "team1_bat_second_avg_strict_before",
    "team2_bat_first_avg_strict_before", "team2_bat_second_avg_strict_before",
    "team1_bat_first_matches_strict_before", "team1_bat_second_matches_strict_before",
    "team2_bat_first_matches_strict_before", "team2_bat_second_matches_strict_before",
] + TEAM_PACE_SPIN_FEATURES
# These are rebuilt from completed Hundred matches in strict prior-date order.
# Existing unversioned Hundred columns are not trusted as leakage-safe history.
HUNDRED_HISTORY_FEATURES = [
    "team1_strength_before", "team2_strength_before",
    "team1_recent_form_5_before", "team2_recent_form_5_before",
    "h2h_team1_win_pct_before", "h2h_matches_before",
    "venue_matches_before", "team1_prior_matches_before",
    "team2_prior_matches_before",
]
HUNDRED_REGULAR_ONLY_FIELDS: set[str] = set()

STRICT_PRIOR_TEAM_FEATURES = [
    "team1_strength_before", "team2_strength_before",
    "team1_recent_form_5_before", "team2_recent_form_5_before",
    "h2h_team1_win_pct_before", "h2h_matches_before", "venue_matches_before",
    "team1_prior_matches_before", "team2_prior_matches_before",
    "team1_recent_win_pct_5_strict_before", "team2_recent_win_pct_5_strict_before",
    "team1_recent_win_pct_10_strict_before", "team2_recent_win_pct_10_strict_before",
    "team1_win_pct_3m_strict_before", "team2_win_pct_3m_strict_before",
    "team1_win_pct_2y_strict_before", "team2_win_pct_2y_strict_before",
    "team1_win_pct_5y_strict_before", "team2_win_pct_5y_strict_before",
    "team1_matches_3m_strict_before", "team2_matches_3m_strict_before",
    "team1_matches_2y_strict_before", "team2_matches_2y_strict_before",
    "team1_matches_5y_strict_before", "team2_matches_5y_strict_before",
    "team1_venue_win_pct_strict_before", "team2_venue_win_pct_strict_before",
    "team1_venue_matches_strict_before", "team2_venue_matches_strict_before",
    "team1_competition_win_pct_strict_before", "team2_competition_win_pct_strict_before",
    "team1_competition_matches_strict_before", "team2_competition_matches_strict_before",
    "team1_runs_for_avg_5_strict_before", "team2_runs_for_avg_5_strict_before",
    "team1_runs_against_avg_5_strict_before", "team2_runs_against_avg_5_strict_before",
    "team1_bat_first_win_pct_strict_before", "team2_bat_first_win_pct_strict_before",
    "team1_bat_second_win_pct_strict_before", "team2_bat_second_win_pct_strict_before",
    "h2h_team1_win_pct_5_strict_before", "h2h_team1_win_pct_10_strict_before",
    "h2h_matches_5_strict_before", "h2h_matches_10_strict_before",
    "h2h_team1_win_pct_3m_strict_before", "h2h_team1_win_pct_2y_strict_before",
    "h2h_team1_win_pct_5y_strict_before",
    "h2h_matches_3m_strict_before", "h2h_matches_2y_strict_before",
    "h2h_matches_5y_strict_before",
    "team1_elo_before", "team2_elo_before", "elo_diff_before",
]
STRICT_PRIOR_BOWLING_FEATURES = [
    "team1_bowling_matches_strict_before", "team2_bowling_matches_strict_before",
    "team1_bowling_wickets_strict_before", "team2_bowling_wickets_strict_before",
    "team1_bowling_average_strict_before", "team2_bowling_average_strict_before",
    "team1_bowling_economy_strict_before", "team2_bowling_economy_strict_before",
    "team1_bowling_strike_rate_strict_before", "team2_bowling_strike_rate_strict_before",
]
PRE_TOSS_FEATURES = list(dict.fromkeys(
    PRE_TOSS_FEATURES + STRICT_PRIOR_TEAM_FEATURES + STRICT_PRIOR_BOWLING_FEATURES
))
POST_TOSS_FEATURES = [
    "toss_win_team1", "toss_decision", "team1_batted_first",
    "toss_winner_batted_first", "toss_bat_team1",
]
FORBIDDEN_FEATURES = {
    "winner", "target_team1_won", "batting_team", "bowling_team",
    "first_innings_runs", "first_innings_wickets", "first_innings_balls",
    "first_innings_run_rate", "second_innings_runs", "second_innings_wickets",
    "second_innings_balls", "second_innings_run_rate",
    "first_innings_powerplay_runs", "first_innings_powerplay_wickets",
    "second_innings_powerplay_runs", "second_innings_powerplay_wickets",
    "outcome_by_runs", "outcome_by_wickets", "outcome_method", "player_of_match",
}
CATEGORICAL_FEATURES = {
    "format", "gender", "category", "event_category", "league_category",
    "competition", "event_name", "team1", "team2", "venue", "source_city",
    "toss_decision",
}


def recency_weight(date_values: Iterable) -> np.ndarray:
    """Preserve existing weights: 3.5 for 2023+, 2.0 for 2020-2022, else 1."""
    years = pd.to_datetime(pd.Series(date_values), errors="coerce").dt.year
    return np.select([years >= 2023, years >= 2020], [3.5, 2.0], default=1.0)


def validate_match_identity(df: pd.DataFrame, label: str) -> None:
    """Reject incomplete match identity; preserve explicit unknown-ground labels."""
    required_identity = {"team1", "team2", "format", "gender", "venue"}
    missing = sorted(required_identity - set(df.columns))
    if missing:
        raise ValueError(f"{label}: match identity columns missing: {missing}")
    for column in sorted(required_identity):
        values = df[column]
        blank = values.isna() | values.astype("string").str.strip().eq("").fillna(True)
        if blank.any():
            raise ValueError(
                f"{label}: {column} identity is missing/blank in {int(blank.sum())} rows."
            )


def add_hundred_prior_history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build Hundred-only history using completed matches on strictly earlier dates.

    All matches on the same calendar date receive the same pre-day history, so
    one result from a match day can never leak into another match on that day.
    Team/H2H/venue histories are isolated by format and gender.
    """
    required = {"_parsed_date", "format", "gender", "team1", "team2", "venue", "winner"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Hundred history source columns missing: {missing}")

    # Work with positional float64 buffers rather than per-cell DataFrame writes.
    # This avoids pandas retaining an imported int64 column dtype for fractional
    # priors (0.5) on newer pandas releases.
    out = df.copy().reset_index(drop=True)
    out["_history_day"] = pd.to_datetime(out["_parsed_date"], errors="coerce").dt.normalize()
    if out["_history_day"].isna().any():
        raise ValueError("Strict-prior history contains invalid calendar dates.")
    history_values = {
        column: np.full(len(out), 0.0, dtype=np.float64)
        for column in HUNDRED_HISTORY_FEATURES
    }
    team_history: dict[tuple[str, str, str], list[int]] = {}
    h2h_history: dict[tuple[str, str, str, str], list[str]] = {}
    venue_history: dict[tuple[str, str, str], int] = {}

    for match_date, day in out.groupby("_history_day", sort=True):
        # First calculate every feature for the entire day from prior dates only.
        for idx, row in day.iterrows():
            fmt = str(row["format"])
            gender = str(row["gender"]).strip().lower()
            t1, t2 = str(row["team1"]), str(row["team2"])
            venue = str(row["venue"])
            h1 = team_history.get((fmt, gender, t1), [])
            h2 = team_history.get((fmt, gender, t2), [])
            h2h_key = (fmt, gender, *sorted((t1, t2)))
            meetings = h2h_history.get(h2h_key, [])[-10:]
            history_values["team1_strength_before"][idx] = float(np.mean(h1)) if h1 else 0.5
            history_values["team2_strength_before"][idx] = float(np.mean(h2)) if h2 else 0.5
            history_values["team1_recent_form_5_before"][idx] = float(np.mean(h1[-5:])) if h1 else 0.5
            history_values["team2_recent_form_5_before"][idx] = float(np.mean(h2[-5:])) if h2 else 0.5
            history_values["h2h_team1_win_pct_before"][idx] = (
                sum(winner == t1 for winner in meetings) / len(meetings)
                if meetings else 0.5
            )
            history_values["h2h_matches_before"][idx] = len(meetings)
            history_values["venue_matches_before"][idx] = venue_history.get((fmt, gender, venue), 0)
            history_values["team1_prior_matches_before"][idx] = len(h1)
            history_values["team2_prior_matches_before"][idx] = len(h2)

        # Only after all same-day features are frozen do those results enter history.
        for _, row in day.iterrows():
            fmt = str(row["format"])
            gender = str(row["gender"]).strip().lower()
            t1, t2, winner = str(row["team1"]), str(row["team2"]), str(row["winner"])
            venue = str(row["venue"])
            # Inference rows intentionally have no winner; they contribute features
            # from prior dates but must never update historical state.
            if winner not in (t1, t2):
                continue
            team_history.setdefault((fmt, gender, t1), []).append(int(winner == t1))
            team_history.setdefault((fmt, gender, t2), []).append(int(winner == t2))
            h2h_key = (fmt, gender, *sorted((t1, t2)))
            h2h_history.setdefault(h2h_key, []).append(winner)
            venue_key = (fmt, gender, venue)
            venue_history[venue_key] = venue_history.get(venue_key, 0) + 1

    for column, values in history_values.items():
        out[column] = pd.Series(values, index=out.index, dtype="float64")
    out = out.drop(columns=["_history_day"])
    return out


def add_strict_prior_scoring_history(df: pd.DataFrame) -> pd.DataFrame:
    """Rebuild ground/competition/format/team scoring priors using earlier dates only.

    All fixtures on the same calendar date see identical prior history. The
    current match's innings totals are added only after that date is scored.
    Unknown venues remain separate normalized labels; no ground is guessed.
    """
    required = {
        "_parsed_date", "format", "gender", "category", "competition",
        "venue", "team1", "team2", "team1_batted_first",
        "first_innings_runs", "second_innings_runs",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Strict-prior scoring history source columns missing: {missing}")

    out = df.copy().reset_index(drop=True)
    out["_history_day"] = pd.to_datetime(out["_parsed_date"], errors="coerce").dt.normalize()
    if out["_history_day"].isna().any():
        raise ValueError("Strict-prior history contains invalid calendar dates.")
    feature_names = [c for c in PRE_TOSS_FEATURES if c.endswith("_strict_before")]
    values = {name: np.full(len(out), np.nan, dtype=np.float64) for name in feature_names}
    count_names = [c for c in feature_names if c.endswith("_matches_strict_before")]
    for name in count_names:
        values[name] = np.zeros(len(out), dtype=np.float64)

    venue_history: dict[tuple[str, str, str], list[tuple[pd.Timestamp, float, float]]] = {}
    competition_history: dict[tuple[str, str, str, str], list[tuple[pd.Timestamp, float, float]]] = {}
    format_history: dict[tuple[str, str, str], list[tuple[pd.Timestamp, float, float]]] = {}
    team_innings_history: dict[tuple[str, str, str, int], list[float]] = {}

    def mean_scores(rows, column_index):
        if not rows:
            return np.nan
        return float(np.mean([row[column_index] for row in rows]))

    def within(rows, current_date, days):
        cutoff = current_date - pd.Timedelta(days=days)
        return [entry for entry in rows if cutoff <= entry[0] < current_date]

    def is_true(value):
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        try:
            return float(value) == 1.0
        except (TypeError, ValueError):
            return str(value).strip().lower() in {"true", "yes", "y"}

    for match_date, day in out.groupby("_history_day", sort=True):
        # Freeze every same-day feature before updating any historical state.
        for idx, row in day.iterrows():
            fmt = str(row["format"])
            gender = str(row["gender"]).strip().lower()
            category = str(row["category"])
            competition = str(row["competition"])
            venue = str(row["venue"])
            team1, team2 = str(row["team1"]), str(row["team2"])
            v_key = (fmt, gender, venue)
            c_key = (fmt, gender, category, competition)
            f_key = (fmt, gender, category)
            v_rows = venue_history.get(v_key, [])
            c_rows = competition_history.get(c_key, [])
            f_rows = format_history.get(f_key, [])

            values["venue_first_innings_avg_strict_before"][idx] = mean_scores(v_rows, 1)
            values["venue_second_innings_avg_strict_before"][idx] = mean_scores(v_rows, 2)
            values["venue_matches_strict_before"][idx] = float(len(v_rows))
            values["competition_first_innings_avg_strict_before"][idx] = mean_scores(c_rows, 1)
            values["competition_second_innings_avg_strict_before"][idx] = mean_scores(c_rows, 2)
            values["competition_matches_strict_before"][idx] = float(len(c_rows))
            values["format_first_innings_avg_strict_before"][idx] = mean_scores(f_rows, 1)
            values["format_second_innings_avg_strict_before"][idx] = mean_scores(f_rows, 2)
            values["format_matches_strict_before"][idx] = float(len(f_rows))

            for days, suffix in ((90, "3m"), (730, "2y"), (1825, "5y")):
                recent = within(v_rows, match_date, days)
                values[f"venue_first_innings_avg_{suffix}_strict_before"][idx] = mean_scores(recent, 1)
                values[f"venue_second_innings_avg_{suffix}_strict_before"][idx] = mean_scores(recent, 2)
                values[f"venue_matches_{suffix}_strict_before"][idx] = float(len(recent))

            # Hierarchical ground fallback: venue (>=3 matches), then competition
            # (>=5), then format/gender/category. No current/future match enters it.
            if len(v_rows) >= 3:
                values["venue_first_innings_avg_backoff_strict_before"][idx] = mean_scores(v_rows, 1)
                values["venue_second_innings_avg_backoff_strict_before"][idx] = mean_scores(v_rows, 2)
            elif len(c_rows) >= 5:
                values["venue_first_innings_avg_backoff_strict_before"][idx] = mean_scores(c_rows, 1)
                values["venue_second_innings_avg_backoff_strict_before"][idx] = mean_scores(c_rows, 2)
            else:
                values["venue_first_innings_avg_backoff_strict_before"][idx] = mean_scores(f_rows, 1)
                values["venue_second_innings_avg_backoff_strict_before"][idx] = mean_scores(f_rows, 2)

            for team, prefix in ((team1, "team1"), (team2, "team2")):
                first_rows = team_innings_history.get((fmt, gender, team, 1), [])
                second_rows = team_innings_history.get((fmt, gender, team, 2), [])
                values[f"{prefix}_bat_first_avg_strict_before"][idx] = (
                    float(np.mean(first_rows)) if first_rows else np.nan
                )
                values[f"{prefix}_bat_second_avg_strict_before"][idx] = (
                    float(np.mean(second_rows)) if second_rows else np.nan
                )
                values[f"{prefix}_bat_first_matches_strict_before"][idx] = float(len(first_rows))
                values[f"{prefix}_bat_second_matches_strict_before"][idx] = float(len(second_rows))

        # Update the history only after all matches on this date have been scored.
        for _, row in day.iterrows():
            fmt = str(row["format"])
            gender = str(row["gender"]).strip().lower()
            category = str(row["category"])
            competition = str(row["competition"])
            venue = str(row["venue"])
            team1, team2 = str(row["team1"]), str(row["team2"])
            first_runs = pd.to_numeric(pd.Series([row["first_innings_runs"]]), errors="coerce").iloc[0]
            second_runs = pd.to_numeric(pd.Series([row["second_innings_runs"]]), errors="coerce").iloc[0]
            if pd.isna(first_runs) or pd.isna(second_runs):
                continue
            first_runs, second_runs = float(first_runs), float(second_runs)
            venue_history.setdefault((fmt, gender, venue), []).append((match_date, first_runs, second_runs))
            competition_history.setdefault((fmt, gender, category, competition), []).append(
                (match_date, first_runs, second_runs)
            )
            format_history.setdefault((fmt, gender, category), []).append(
                (match_date, first_runs, second_runs)
            )
            first_team, second_team = (
                (team1, team2) if is_true(row["team1_batted_first"]) else (team2, team1)
            )
            team_innings_history.setdefault((fmt, gender, first_team, 1), []).append(first_runs)
            team_innings_history.setdefault((fmt, gender, second_team, 2), []).append(second_runs)

    for name, array in values.items():
        out[name] = pd.Series(array, index=out.index, dtype="float64")
    out = out.drop(columns=["_history_day"])
    return out


def exclude_unsupported_results(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Exclude DLS/revised-target and tied-main-innings matches from training.

    These outcomes are unsupported for the production prediction contract and
    must not teach ordinary match-winner or score models.
    """
    keep = pd.Series(True, index=df.index)
    report = {"dls_or_revised_target": 0, "tied_main_innings": 0}
    if "outcome_method" in df.columns:
        dls = df["outcome_method"].astype("string").fillna("").str.contains(
            r"d\s*/\s*l|dls|duckworth|lewis|stern|super.?over|bowl.?out",
            case=False, regex=True,
        )
        report["dls_or_revised_target"] = int(dls.sum())
        keep &= ~dls
    if {"first_innings_runs", "second_innings_runs"}.issubset(df.columns):
        first = pd.to_numeric(df["first_innings_runs"], errors="coerce")
        second = pd.to_numeric(df["second_innings_runs"], errors="coerce")
        tied = first.notna() & second.notna() & first.gt(0) & first.eq(second)
        report["tied_main_innings"] = int((tied & keep).sum())
        keep &= ~tied
    cleaned = df.loc[keep].copy()
    if cleaned.empty:
        raise ValueError("No supported completed matches remain after DLS/tie filtering.")
    print(
        f"Excluded unsupported results ({report['dls_or_revised_target']} DLS/revised, "
        f"{report['tied_main_innings']} tied/super-over); retained={len(cleaned)}"
    )
    return cleaned, report


def add_strict_prior_team_history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build leakage-safe team form, H2H, venue/competition records and Elo.

    Every match on the same date sees only matches from earlier dates. Results
    and Elo updates are applied after the full date group has been scored.
    """
    required = {
        "_parsed_date", "category", "format", "gender", "team1", "team2",
        "winner", "venue", "competition", "team1_batted_first",
        "first_innings_runs", "second_innings_runs",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Strict-prior team history source columns missing: {missing}")

    out = df.copy().reset_index(drop=True)
    out["_history_day"] = pd.to_datetime(out["_parsed_date"], errors="coerce").dt.normalize()
    if out["_history_day"].isna().any():
        raise ValueError("Strict-prior history contains invalid calendar dates.")
    values = {
        name: np.full(len(out), np.nan, dtype=np.float64)
        for name in STRICT_PRIOR_TEAM_FEATURES
    }
    for name in STRICT_PRIOR_TEAM_FEATURES:
        if (
            name in {"h2h_matches_before", "venue_matches_before", "team1_prior_matches_before", "team2_prior_matches_before"}
            or name.endswith("_matches_3m_strict_before")
            or name.endswith("_matches_2y_strict_before")
            or name.endswith("_matches_5y_strict_before")
            or name.endswith("_matches_strict_before")
            or name.startswith("h2h_matches_")
        ):
            values[name] = np.zeros(len(out), dtype=np.float64)

    team_history = {}
    h2h_history = {}
    venue_history_counts = {}
    elo_ratings = {}

    def key_text(value):
        return str(value or "").strip().casefold()

    def bool_flag(value):
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        try:
            return float(value) == 1.0
        except (TypeError, ValueError):
            return str(value).strip().lower() in {"true", "yes", "y"}

    def mean_or_nan(items):
        return float(np.mean(items)) if items else np.nan

    def summarize(entries, current_date, days=None):
        if days is None:
            return entries
        cutoff = current_date - pd.Timedelta(days=days)
        return [entry for entry in entries if cutoff <= entry[0] < current_date]

    def assign_team(prefix, entries, current_date, venue_key, competition_key, idx):
        recent5 = entries[-5:]
        recent10 = entries[-10:]
        values[f"{prefix}_strength_before"][idx] = mean_or_nan([e[1] for e in entries]) if entries else 0.5
        values[f"{prefix}_recent_form_5_before"][idx] = mean_or_nan([e[1] for e in recent5]) if recent5 else 0.5
        values[f"{prefix}_prior_matches_before"][idx] = float(len(entries))
        values[f"{prefix}_recent_win_pct_5_strict_before"][idx] = mean_or_nan([e[1] for e in recent5])
        values[f"{prefix}_recent_win_pct_10_strict_before"][idx] = mean_or_nan([e[1] for e in recent10])
        for days, suffix in ((90, "3m"), (730, "2y"), (1825, "5y")):
            window = summarize(entries, current_date, days)
            values[f"{prefix}_win_pct_{suffix}_strict_before"][idx] = mean_or_nan([e[1] for e in window])
            values[f"{prefix}_matches_{suffix}_strict_before"][idx] = float(len(window))
        venue_rows = [e for e in entries if e[5] == venue_key]
        competition_rows = [e for e in entries if e[6] == competition_key]
        values[f"{prefix}_venue_win_pct_strict_before"][idx] = mean_or_nan([e[1] for e in venue_rows])
        values[f"{prefix}_venue_matches_strict_before"][idx] = float(len(venue_rows))
        values[f"{prefix}_competition_win_pct_strict_before"][idx] = mean_or_nan([e[1] for e in competition_rows])
        values[f"{prefix}_competition_matches_strict_before"][idx] = float(len(competition_rows))
        values[f"{prefix}_runs_for_avg_5_strict_before"][idx] = mean_or_nan([e[2] for e in recent5])
        values[f"{prefix}_runs_against_avg_5_strict_before"][idx] = mean_or_nan([e[3] for e in recent5])
        first_rows = [e for e in entries if e[4]]
        second_rows = [e for e in entries if not e[4]]
        values[f"{prefix}_bat_first_win_pct_strict_before"][idx] = mean_or_nan([e[1] for e in first_rows])
        values[f"{prefix}_bat_second_win_pct_strict_before"][idx] = mean_or_nan([e[1] for e in second_rows])

    for match_date, day in out.groupby("_history_day", sort=True):
        pending_team_updates = []
        pending_h2h_updates = []
        pending_venue_updates = []
        pending_elo_deltas = {}

        # Score all same-day matches against a frozen prior-history snapshot.
        for idx, row in day.iterrows():
            category = key_text(row["category"] or row["format"])
            gender = key_text(row["gender"])
            team1 = key_text(row["team1"])
            team2 = key_text(row["team2"])
            venue = key_text(row["venue"])
            competition = key_text(row["competition"])
            team1_key = (category, gender, team1)
            team2_key = (category, gender, team2)
            entries1 = team_history.get(team1_key, [])
            entries2 = team_history.get(team2_key, [])
            assign_team("team1", entries1, match_date, venue, competition, idx)
            assign_team("team2", entries2, match_date, venue, competition, idx)

            pair_key = (category, gender, tuple(sorted((team1, team2))))
            h2h_rows = h2h_history.get(pair_key, [])
            h2h1 = [1.0 if winner_key == team1 else 0.0 for _, winner_key in h2h_rows]
            prior_h2h_10 = h2h1[-10:]
            values["h2h_team1_win_pct_before"][idx] = mean_or_nan(prior_h2h_10) if prior_h2h_10 else 0.5
            values["h2h_matches_before"][idx] = float(len(prior_h2h_10))
            values["venue_matches_before"][idx] = float(venue_history_counts.get((category, gender, venue), 0))
            values["h2h_team1_win_pct_5_strict_before"][idx] = mean_or_nan(h2h1[-5:])
            values["h2h_team1_win_pct_10_strict_before"][idx] = mean_or_nan(h2h1[-10:])
            values["h2h_matches_5_strict_before"][idx] = float(min(5, len(h2h_rows)))
            values["h2h_matches_10_strict_before"][idx] = float(min(10, len(h2h_rows)))
            for days, suffix in ((90, "3m"), (730, "2y"), (1825, "5y")):
                h2h_window = summarize(h2h_rows, match_date, days)
                h2h_wins = sum(1 for _, winner_key in h2h_window if winner_key == team1)
                values[f"h2h_team1_win_pct_{suffix}_strict_before"][idx] = (
                    float(h2h_wins / len(h2h_window)) if h2h_window else np.nan
                )
                values[f"h2h_matches_{suffix}_strict_before"][idx] = float(len(h2h_window))

            elo1 = elo_ratings.get(team1_key, 1500.0)
            elo2 = elo_ratings.get(team2_key, 1500.0)
            values["team1_elo_before"][idx] = elo1
            values["team2_elo_before"][idx] = elo2
            values["elo_diff_before"][idx] = elo1 - elo2

            winner_key = key_text(row["winner"])
            if winner_key not in {team1, team2}:
                continue
            team1_first = bool_flag(row["team1_batted_first"])
            first_runs = pd.to_numeric(pd.Series([row["first_innings_runs"]]), errors="coerce").iloc[0]
            second_runs = pd.to_numeric(pd.Series([row["second_innings_runs"]]), errors="coerce").iloc[0]
            if pd.isna(first_runs) or pd.isna(second_runs):
                continue
            first_runs, second_runs = float(first_runs), float(second_runs)
            team1_runs, team2_runs = (
                (first_runs, second_runs) if team1_first else (second_runs, first_runs)
            )
            pending_team_updates.append((
                team1_key, (match_date, float(winner_key == team1), team1_runs, team2_runs, team1_first, venue, competition)
            ))
            pending_team_updates.append((
                team2_key, (match_date, float(winner_key == team2), team2_runs, team1_runs, not team1_first, venue, competition)
            ))
            pending_h2h_updates.append((pair_key, (match_date, winner_key)))
            pending_venue_updates.append((category, gender, venue))

            expected1 = 1.0 / (1.0 + 10.0 ** ((elo2 - elo1) / 400.0))
            actual1 = 1.0 if winner_key == team1 else 0.0
            delta = 20.0 * (actual1 - expected1)
            pending_elo_deltas[team1_key] = pending_elo_deltas.get(team1_key, 0.0) + delta
            pending_elo_deltas[team2_key] = pending_elo_deltas.get(team2_key, 0.0) - delta

        # Apply outcomes only after every fixture on the date has been scored.
        for team_key, entry in pending_team_updates:
            team_history.setdefault(team_key, []).append(entry)
        for pair_key, entry in pending_h2h_updates:
            h2h_history.setdefault(pair_key, []).append(entry)
        for venue_key in pending_venue_updates:
            venue_history_counts[venue_key] = venue_history_counts.get(venue_key, 0) + 1
        for team_key, delta in pending_elo_deltas.items():
            elo_ratings[team_key] = elo_ratings.get(team_key, 1500.0) + delta

    for name, array in values.items():
        out[name] = pd.Series(array, index=out.index, dtype="float64")
    out = out.drop(columns=["_history_day"])
    return out


def add_strict_prior_bowling_history(df: pd.DataFrame) -> pd.DataFrame:
    """Rebuild team bowling aggregates using completed matches from prior dates only.

    Runs conceded and wickets taken are derived from the opposition innings summary.
    Same-day matches share a frozen history snapshot; incomplete innings do not update it.
    """
    required = {
        "_parsed_date", "category", "format", "gender", "team1", "team2",
        "team1_batted_first", "first_innings_runs", "first_innings_wickets",
        "first_innings_balls", "second_innings_runs", "second_innings_wickets",
        "second_innings_balls",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Strict-prior bowling source columns missing: {missing}")

    out = df.copy().reset_index(drop=True)
    out["_bowling_history_day"] = pd.to_datetime(out["_parsed_date"], errors="coerce").dt.normalize()
    if out["_bowling_history_day"].isna().any():
        raise ValueError("Strict-prior bowling history contains invalid calendar dates.")

    feature_names = []
    for side in ("team1", "team2"):
        feature_names.extend([
            f"{side}_bowling_matches_strict_before",
            f"{side}_bowling_wickets_strict_before",
            f"{side}_bowling_average_strict_before",
            f"{side}_bowling_economy_strict_before",
            f"{side}_bowling_strike_rate_strict_before",
        ])
    values = {
        name: np.zeros(len(out), dtype=np.float64)
        if name.endswith("_matches_strict_before") or name.endswith("_wickets_strict_before")
        else np.full(len(out), np.nan, dtype=np.float64)
        for name in feature_names
    }
    history = {}

    def text_key(value):
        return str(value).strip().casefold() if pd.notna(value) else ""

    def bool_value(value):
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        try:
            return float(value) == 1.0
        except (TypeError, ValueError):
            return str(value).strip().lower() in {"true", "yes", "y"}

    def number(row, field):
        return pd.to_numeric(pd.Series([row[field]]), errors="coerce").iloc[0]

    for match_date, day in out.groupby("_bowling_history_day", sort=True):
        pending = []
        # All rows for a calendar date are scored before any of their results
        # are added to the team bowling history.
        for idx, row in day.iterrows():
            category = text_key(row["category"])
            fmt = text_key(row["format"])
            gender = text_key(row["gender"])
            team1 = text_key(row["team1"])
            team2 = text_key(row["team2"])
            key1 = (category, fmt, gender, team1)
            key2 = (category, fmt, gender, team2)
            for side, key in (("team1", key1), ("team2", key2)):
                prior = history.get(key, {"matches": 0, "runs": 0.0, "wickets": 0.0, "balls": 0.0})
                values[f"{side}_bowling_matches_strict_before"][idx] = float(prior["matches"])
                values[f"{side}_bowling_wickets_strict_before"][idx] = float(prior["wickets"])
                if prior["wickets"] > 0:
                    values[f"{side}_bowling_average_strict_before"][idx] = (
                        prior["runs"] / prior["wickets"]
                    )
                    values[f"{side}_bowling_strike_rate_strict_before"][idx] = (
                        prior["balls"] / prior["wickets"]
                    )
                balls_per_over = number(row, "balls_per_over") if "balls_per_over" in row.index else np.nan
                if pd.isna(balls_per_over) or balls_per_over <= 0:
                    balls_per_over = 5.0 if fmt == "100ball" else 6.0
                if prior["balls"] > 0:
                    values[f"{side}_bowling_economy_strict_before"][idx] = (
                        prior["runs"] / (prior["balls"] / balls_per_over)
                    )

            first_runs = number(row, "first_innings_runs")
            first_wickets = number(row, "first_innings_wickets")
            first_balls = number(row, "first_innings_balls")
            second_runs = number(row, "second_innings_runs")
            second_wickets = number(row, "second_innings_wickets")
            second_balls = number(row, "second_innings_balls")
            stats = (first_runs, first_wickets, first_balls, second_runs, second_wickets, second_balls)
            if any(pd.isna(v) for v in stats):
                continue
            if min(first_runs, first_wickets, first_balls, second_runs, second_wickets, second_balls) < 0:
                continue
            if first_balls <= 0 or second_balls <= 0:
                continue

            if bool_value(row["team1_batted_first"]):
                team1_bowling = (float(second_runs), float(second_wickets), float(second_balls))
                team2_bowling = (float(first_runs), float(first_wickets), float(first_balls))
            else:
                team1_bowling = (float(first_runs), float(first_wickets), float(first_balls))
                team2_bowling = (float(second_runs), float(second_wickets), float(second_balls))
            pending.append((key1, team1_bowling))
            pending.append((key2, team2_bowling))

        for key, (runs, wickets, balls) in pending:
            prior = history.setdefault(
                key, {"matches": 0, "runs": 0.0, "wickets": 0.0, "balls": 0.0}
            )
            prior["matches"] += 1
            prior["runs"] += runs
            prior["wickets"] += wickets
            prior["balls"] += balls

    for name, array in values.items():
        out[name] = pd.Series(array, index=out.index, dtype="float64")
    return out.drop(columns=["_bowling_history_day"])


def prepare_history_frame(
    frame: pd.DataFrame, label: str, include_pace_spin: bool = True
) -> pd.DataFrame:
    """Apply the exact strict-prior feature pipeline to an in-memory match frame."""
    required = {"match_id", "date", "team1", "team2", "format", "gender", "venue", "winner"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{label}: required columns missing: {missing}")
    if frame.columns.duplicated().any():
        raise ValueError(f"{label}: duplicate column names.")
    if (
        frame["match_id"].isna().any()
        or frame["match_id"].astype("string").str.strip().eq("").any()
        or frame["match_id"].duplicated().any()
    ):
        raise ValueError(f"{label}: match_id is missing, blank, or duplicated.")
    validate_match_identity(frame, label)
    dates = pd.to_datetime(frame["date"], errors="coerce")
    if dates.isna().any():
        raise ValueError(f"{label}: date contains invalid/missing values.")
    if frame["team1"].eq(frame["team2"]).any():
        raise ValueError(f"{label}: team1 and team2 are identical in a row.")
    valid_winner = frame["winner"].notna() & (
        frame["winner"].eq(frame["team1"]) | frame["winner"].eq(frame["team2"])
    )
    if not valid_winner.all():
        raise ValueError(f"{label}: winner is missing or outside team1/team2.")

    df = frame.copy()
    df, unsupported_report = exclude_unsupported_results(df)
    df["_parsed_date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["_parsed_date"].isna().any():
        raise ValueError(f"{label}: date became invalid after unsupported-result filtering.")
    df["target_team1_won"] = df["winner"].eq(df["team1"]).astype("int8")
    df = df.sort_values(["_parsed_date", "match_id"], kind="mergesort").reset_index(drop=True)
    if label == "hundred":
        df = add_hundred_prior_history_features(df)
    if include_pace_spin:
        df = add_team_pace_spin_history(df, label)
    else:
        for column in TEAM_PACE_SPIN_FEATURES:
            if column not in df.columns:
                df[column] = np.nan
    df = add_strict_prior_scoring_history(df)
    df = add_strict_prior_team_history_features(df)
    df = add_strict_prior_bowling_history(df)
    return df


def load_and_validate(path: Path, label: str) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"{label} dataset missing: {path}")
    return prepare_history_frame(pd.read_csv(path), label, include_pace_spin=True)


def validate_feature_schema(df: pd.DataFrame, dataset: str) -> None:
    # Quarantined V4 history fields are not required from either exported dataset.
    expected_pre = [
        c for c in PRE_TOSS_FEATURES
        if c not in QUARANTINED_V4_HISTORY_FEATURES
    ]
    if dataset == "hundred":
        expected_pre += HUNDRED_HISTORY_FEATURES
    missing_pre = sorted(set(expected_pre) - set(df.columns))
    missing_post = sorted(set(POST_TOSS_FEATURES) - set(df.columns))
    if missing_pre or missing_post:
        raise ValueError(
            f"{dataset}: audited feature schema incomplete; "
            f"missing pre-toss={missing_pre}; missing post-toss={missing_post}"
        )


def feature_columns(
    df: pd.DataFrame, post_toss: bool, dataset: str | None = None
) -> list[str]:
    # Regular V4 history fields remain quarantined until their provenance is
    # verified. Hundred may use only the separately rebuilt strict-prior fields.
    if dataset is None:
        # Default to regular. Hundred must be explicitly identified; a shared
        # column name alone is not reliable evidence of dataset identity.
        dataset = "regular"
    active_pre = [
        c for c in PRE_TOSS_FEATURES
        if c not in QUARANTINED_V4_HISTORY_FEATURES
    ]
    if dataset == "hundred":
        active_pre += [
            c for c in HUNDRED_HISTORY_FEATURES if c in df.columns
        ]
    selected = active_pre + (POST_TOSS_FEATURES if post_toss else [])
    cols = list(dict.fromkeys(c for c in selected if c in df.columns))
    forbidden = sorted(set(cols) & FORBIDDEN_FEATURES)
    if forbidden:
        raise ValueError(f"Forbidden post-match/target fields selected: {forbidden}")
    if not cols:
        raise ValueError("No eligible model features found.")
    return cols


def chronological_split(df: pd.DataFrame, train_fraction: float = 0.80):
    """Split chronologically by calendar day; all same-day matches stay together."""
    if not 0.5 <= train_fraction < 1.0:
        raise ValueError("train_fraction must be between 0.5 and 1.0.")
    history_days = pd.to_datetime(df["_parsed_date"], errors="coerce").dt.normalize()
    if history_days.isna().any():
        raise ValueError("Chronological split contains invalid calendar dates.")
    boundary_index = min(max(1, int(len(df) * train_fraction)), len(df) - 1)
    cutoff_date = history_days.iloc[boundary_index]
    train_mask = history_days < cutoff_date
    test_mask = history_days >= cutoff_date
    train = df.loc[train_mask].copy()
    test = df.loc[test_mask].copy()
    if train.empty or test.empty:
        raise ValueError("Chronological split produced an empty partition.")
    if history_days.loc[train.index].max() >= history_days.loc[test.index].min():
        raise AssertionError("Chronological split overlaps calendar dates.")
    return train, test, cutoff_date


def chronological_train_validation_test_split(df: pd.DataFrame):
    """Keep the latest 20% as final test; use the prior 80% for train/validation."""
    train_validation, test, test_cutoff = chronological_split(df, 0.80)
    train, validation, validation_cutoff = chronological_split(
        train_validation, 0.85
    )
    if train["_parsed_date"].max() >= validation["_parsed_date"].min():
        raise AssertionError("Train/validation dates overlap.")
    if validation["_parsed_date"].max() >= test["_parsed_date"].min():
        raise AssertionError("Validation/test dates overlap.")
    for name, part in (
        ("train", train), ("validation", validation), ("test", test)
    ):
        if part["target_team1_won"].nunique() < 2:
            raise ValueError(
                f"{name} partition contains only one target class; "
                "chronological evaluation is not statistically usable."
            )
    return train, validation, test, validation_cutoff, test_cutoff


def prepare_matrix(train: pd.DataFrame, other: pd.DataFrame, columns: list[str]):
    """Fit category vocabulary on train only; unseen categories become missing."""
    x_train = train[columns].copy()
    x_other = other[columns].copy()
    cat_cols = [c for c in columns if c in CATEGORICAL_FEATURES]
    for col in cat_cols:
        categories = pd.Index(x_train[col].dropna().astype(str).unique())
        x_train[col] = pd.Categorical(x_train[col].astype("string"), categories=categories)
        x_other[col] = pd.Categorical(x_other[col].astype("string"), categories=categories)
    for col in columns:
        if col not in cat_cols:
            x_train[col] = pd.to_numeric(x_train[col], errors="coerce")
            x_other[col] = pd.to_numeric(x_other[col], errors="coerce")
    return x_train, x_other, cat_cols


def prepare_holdout_matrix(train: pd.DataFrame, holdout: pd.DataFrame, columns: list[str]):
    """Prepare holdout features using training-only category vocabulary."""
    _, x_holdout, _ = prepare_matrix(train, holdout, columns)
    return x_holdout


def feature_variants(columns: list[str]) -> dict[str, list[str]]:
    """Compare full, label-light, and low-cardinality history-led variants."""
    full = list(columns)
    history = [
        c for c in full
        if c not in {"event_name", "source_city", "competition", "team1", "team2", "venue"}
    ]
    low_cardinality = [
        c for c in history
        if c not in {"league_category", "event_category"}
    ]
    variants = {"full_audited": full}
    if history and history != full:
        variants["history_without_team_venue_labels"] = history
    if low_cardinality and low_cardinality != history:
        variants["history_low_cardinality"] = low_cardinality
    return variants


MODEL_CONFIGS = {
    "standard": {
        "n_estimators": 350, "learning_rate": 0.04, "max_depth": 6,
        "num_leaves": 31, "min_child_samples": 20,
        "reg_lambda": 0.0, "reg_alpha": 0.0,
        "subsample": 0.8, "colsample_bytree": 0.8,
    },
    "regularized": {
        "n_estimators": 800, "learning_rate": 0.025, "max_depth": 3,
        "num_leaves": 7, "min_child_samples": 40,
        "reg_lambda": 5.0, "reg_alpha": 0.5,
        "subsample": 0.8, "colsample_bytree": 0.8,
    },
}


def iter_training_groups(df: pd.DataFrame, label: str):
    """Return format/gender groups plus pooled regular models per gender."""
    if label == "regular":
        for key, group in df.groupby(["category", "gender"], sort=True):
            category, gender = key
            yield f"regular_{str(category).lower()}_{str(gender).lower()}", group.copy()
        for gender in sorted(df["gender"].dropna().astype(str).unique()):
            group = df.loc[df["gender"].astype(str) == gender].copy()
            yield f"regular_pooled_{gender.lower()}", group
    else:
        # A scalar groupby key keeps stable directory names across pandas versions.
        for gender, group in df.groupby("gender", sort=True):
            yield f"hundred_{str(gender).lower()}", group.copy()




def elo_probability_from_diff(elo_diff) -> np.ndarray:
    """Convert the strict-prior Elo rating difference to a neutral Elo win probability."""
    diff = pd.to_numeric(pd.Series(elo_diff), errors="coerce").fillna(0.0).to_numpy(dtype=float)
    return 1.0 / (1.0 + np.power(10.0, -diff / 400.0))


def select_elo_blend_weight(y_true, model_probability, elo_probability) -> tuple[float, float]:
    """Choose the LightGBM/Elo blend using validation labels only."""
    from sklearn.metrics import log_loss

    y = np.asarray(y_true, dtype=int)
    model_p = np.clip(np.asarray(model_probability, dtype=float), 1e-6, 1 - 1e-6)
    elo_p = np.clip(np.asarray(elo_probability, dtype=float), 1e-6, 1 - 1e-6)
    candidates = []
    for weight in np.linspace(0.0, 1.0, 21):
        blended = np.clip(weight * model_p + (1.0 - weight) * elo_p, 1e-6, 1 - 1e-6)
        candidates.append((float(log_loss(y, blended, labels=[0, 1])), -float(weight), float(weight)))
    loss, _, selected_weight = min(candidates)
    return selected_weight, loss


def evaluate_and_save(df: pd.DataFrame, dataset: str, stage: str, columns: list[str]):
    import lightgbm as lgb
    from sklearn.metrics import (
        accuracy_score, roc_auc_score, log_loss, brier_score_loss,
    )

    train, validation, test, validation_cutoff, test_cutoff = (
        chronological_train_validation_test_split(df)
    )
    validation_results = []
    for variant_name, selected in feature_variants(columns).items():
        if not selected:
            continue
        x_train, x_validation, cat_cols = prepare_matrix(train, validation, selected)
        for config_name, config in MODEL_CONFIGS.items():
            model = lgb.LGBMClassifier(
                **config, random_state=42, n_jobs=1, verbose=-1,
            )
            model.fit(
                x_train, train["target_team1_won"],
                sample_weight=recency_weight(train["_parsed_date"]),
                eval_set=[(x_validation, validation["target_team1_won"])],
                callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
                categorical_feature=cat_cols,
            )
            val_probability = model.predict_proba(x_validation)[:, 1]
            validation_results.append({
                "variant": variant_name,
                "config": config_name,
                "features": selected,
                "best_iteration": int(model.best_iteration_ or config["n_estimators"]),
                "log_loss": float(log_loss(validation["target_team1_won"], val_probability, labels=[0, 1])),
                "brier": float(brier_score_loss(validation["target_team1_won"], val_probability)),
                "accuracy": float(accuracy_score(validation["target_team1_won"], val_probability >= 0.5)),
                "_val_probability": val_probability,
            })
    if not validation_results:
        raise ValueError(f"{dataset}/{stage}: no eligible feature/config candidate.")
    selected_result = min(
        validation_results,
        key=lambda item: (item["log_loss"], item["brier"]),
    )
    selected_variant = selected_result["variant"]
    selected_config = selected_result["config"]
    columns = selected_result["features"]
    best_iteration = selected_result["best_iteration"]
    selected_validation_probability = selected_result["_val_probability"]
    final_params = dict(MODEL_CONFIGS[selected_config])
    final_params["n_estimators"] = max(1, best_iteration)

    # Refit only the validation-selected feature set, configuration and iteration.
    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id"], kind="mergesort"
    )
    x_development, _, development_cat_cols = prepare_matrix(
        development, development, columns
    )
    final_model = lgb.LGBMClassifier(
        **final_params, random_state=42, n_jobs=1, verbose=-1,
    )
    final_model.fit(
        x_development, development["target_team1_won"],
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=development_cat_cols,
    )

    # Final chronological holdout is scored once, after all selection is complete.
    x_test = prepare_holdout_matrix(development, test, columns)
    raw_model_probabilities = final_model.predict_proba(x_test)[:, 1]
    elo_validation_probabilities = elo_probability_from_diff(validation["elo_diff_before"])
    elo_test_probabilities = elo_probability_from_diff(test["elo_diff_before"])
    elo_blend_weight, elo_blend_validation_log_loss = select_elo_blend_weight(
        validation["target_team1_won"],
        selected_validation_probability,
        elo_validation_probabilities,
    )
    probabilities = np.clip(
        elo_blend_weight * raw_model_probabilities
        + (1.0 - elo_blend_weight) * elo_test_probabilities,
        1e-6, 1.0 - 1e-6,
    )
    predictions = (probabilities >= 0.5).astype("int8")
    baseline_probability = float(development["target_team1_won"].mean())
    baseline_probabilities = np.full(len(test), baseline_probability, dtype=float)
    metrics = {
        "dataset": dataset,
        "stage": stage,
        "selected_feature_variant": selected_variant,
        "selected_hyperparameter_config": selected_config,
        "selected_hyperparameters": final_params,
        "selected_validation_log_loss": float(selected_result["log_loss"]),
        "selected_validation_brier": float(selected_result["brier"]),
        "selected_validation_accuracy": float(selected_result["accuracy"]),
        "validation_variant_metrics": [
            {k: v for k, v in item.items() if k not in {"features", "_val_probability"}}
            for item in validation_results
        ],
        "rows_total": int(len(df)),
        "train_rows": int(len(train)),
        "validation_rows": int(len(validation)),
        "test_rows": int(len(test)),
        "train_last_date": str(train["_parsed_date"].max().date()),
        "validation_first_date": str(validation["_parsed_date"].min().date()),
        "validation_last_date": str(validation["_parsed_date"].max().date()),
        "test_first_date": str(test["_parsed_date"].min().date()),
        "validation_cutoff_date": str(pd.Timestamp(validation_cutoff).date()),
        "test_cutoff_date": str(pd.Timestamp(test_cutoff).date()),
        "accuracy": float(accuracy_score(test["target_team1_won"], predictions)),
        "log_loss": float(log_loss(test["target_team1_won"], probabilities, labels=[0, 1])),
        "brier": float(brier_score_loss(test["target_team1_won"], probabilities)),
        "auc": (
            float(roc_auc_score(test["target_team1_won"], probabilities))
            if test["target_team1_won"].nunique() == 2 else None
        ),
        "raw_model_holdout": {
            "accuracy": float(accuracy_score(test["target_team1_won"], raw_model_probabilities >= 0.5)),
            "log_loss": float(log_loss(test["target_team1_won"], raw_model_probabilities, labels=[0, 1])),
            "brier": float(brier_score_loss(test["target_team1_won"], raw_model_probabilities)),
            "auc": float(roc_auc_score(test["target_team1_won"], raw_model_probabilities))
                if test["target_team1_won"].nunique() == 2 else None,
        },
        "elo_baseline_holdout": {
            "accuracy": float(accuracy_score(test["target_team1_won"], elo_test_probabilities >= 0.5)),
            "log_loss": float(log_loss(test["target_team1_won"], elo_test_probabilities, labels=[0, 1])),
            "brier": float(brier_score_loss(test["target_team1_won"], elo_test_probabilities)),
            "auc": float(roc_auc_score(test["target_team1_won"], elo_test_probabilities))
                if test["target_team1_won"].nunique() == 2 else None,
        },
        "elo_blend_model_weight": float(elo_blend_weight),
        "elo_blend_validation_log_loss": float(elo_blend_validation_log_loss),
        "elo_blend_selection": "LightGBM/Elo blend weight selected by chronological validation log loss only; holdout labels are not used for blend selection.",
        "baseline_probability_team1_wins": baseline_probability,
        "baseline_accuracy": float(accuracy_score(
            test["target_team1_won"],
            np.full(len(test), int(baseline_probability >= 0.5)),
        )),
        "baseline_log_loss": float(log_loss(
            test["target_team1_won"], baseline_probabilities, labels=[0, 1]
        )),
        "baseline_brier": float(brier_score_loss(
            test["target_team1_won"], baseline_probabilities
        )),
        "best_iteration": best_iteration,
        "final_refit_n_estimators": int(final_model.n_estimators),
        "features": columns,
        "categorical_features": development_cat_cols,
        "top_feature_importance": sorted(
            [
                {"feature": name, "importance": int(value)}
                for name, value in zip(columns, final_model.feature_importances_)
            ],
            key=lambda item: item["importance"],
            reverse=True,
        )[:15],
        "metrics_by_format": {},
        "validation_metrics_by_format": {},
        "evaluation_protocol": (
            "feature variant and hyperparameters selected on chronological validation; "
            "final refit on train+validation; chronological holdout scored once"
        ),
    }
    if dataset.startswith("regular_pooled") and "category" in validation.columns:
        validation_blended = np.clip(
            elo_blend_weight * selected_validation_probability
            + (1.0 - elo_blend_weight) * elo_validation_probabilities,
            1e-6, 1.0 - 1e-6,
        )
        validation_probability_series = pd.Series(validation_blended, index=validation.index)
        for category, category_rows in validation.groupby("category", sort=True):
            y = category_rows["target_team1_won"]
            p = validation_probability_series.loc[category_rows.index]
            metrics["validation_metrics_by_format"][str(category)] = {
                "rows": int(len(category_rows)),
                "accuracy": float(accuracy_score(y, p >= 0.5)),
                "log_loss": float(log_loss(y, p, labels=[0, 1])),
                "brier": float(brier_score_loss(y, p)),
                "auc": float(roc_auc_score(y, p)) if y.nunique() == 2 else None,
            }
    if dataset.startswith("regular_pooled") and "category" in test.columns:
        probability_series = pd.Series(probabilities, index=test.index)
        for category, category_rows in test.groupby("category", sort=True):
            y = category_rows["target_team1_won"]
            p = probability_series.loc[category_rows.index]
            category_baseline = float(development.loc[
                development["category"].eq(category), "target_team1_won"
            ].mean())
            category_baseline = (
                baseline_probability if pd.isna(category_baseline) else category_baseline
            )
            metrics["metrics_by_format"][str(category)] = {
                "rows": int(len(category_rows)),
                "accuracy": float(accuracy_score(y, p >= 0.5)),
                "log_loss": float(log_loss(y, p, labels=[0, 1])),
                "brier": float(brier_score_loss(y, p)),
                "auc": float(roc_auc_score(y, p)) if y.nunique() == 2 else None,
                "baseline_accuracy": float(accuracy_score(
                    y, np.full(len(y), int(category_baseline >= 0.5))
                )),
            }
    out_dir = OUTPUT_ROOT / "exact-best-iteration" / dataset / stage
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "candidate_model.pkl").open("wb") as handle:
        pickle.dump(final_model, handle)
    with (out_dir / "metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metrics, handle, indent=2)
    print(
        f"\n{dataset}/{stage}: variant={selected_variant}; config={selected_config}; "
        f"test accuracy={metrics['accuracy']:.4f}; "
        f"test log_loss={metrics['log_loss']:.4f}; "
        f"baseline log_loss={metrics['baseline_log_loss']:.4f}; "
        f"best_iteration={best_iteration}; saved_trees={final_model.n_estimators}"
    )
    print(json.dumps(metrics, indent=2))



def orient_to_first_batting_team(df: pd.DataFrame, target_innings: int = 1) -> pd.DataFrame:
    """Orient historical rows so team1 is the batting side for target_innings."""
    if target_innings not in (1, 2):
        raise ValueError("target_innings must be 1 or 2.")
    out = df.copy()
    if "team1_batted_first" not in out.columns:
        raise ValueError("Score training requires team1_batted_first.")
    def _bool_flag(value):
        if isinstance(value, (bool, np.bool_)):
            return bool(value)
        if pd.isna(value):
            return False
        try:
            return float(value) == 1.0
        except (TypeError, ValueError):
            return str(value).strip().lower() in {"true", "yes", "y"}

    team1_first = out["team1_batted_first"].map(_bool_flag)
    # If predicting innings 1, team1 must be the first-innings batting side.
    # If predicting innings 2, team1 must be the chasing/second-innings side.
    mask = ~team1_first if target_innings == 1 else team1_first
    pairs = [("team1", "team2")]
    for left in list(dict.fromkeys(PRE_TOSS_FEATURES + HUNDRED_HISTORY_FEATURES)):
        if left.startswith("team1_"):
            right = "team2_" + left[len("team1_"):]
            if right in out.columns:
                pairs.append((left, right))
    for left, right in pairs:
        temp = out.loc[mask, left].copy()
        out.loc[mask, left] = out.loc[mask, right].to_numpy()
        out.loc[mask, right] = temp.to_numpy()
    if "h2h_team1_win_pct_before" in out.columns:
        out.loc[mask, "h2h_team1_win_pct_before"] = (
            1.0 - pd.to_numeric(
                out.loc[mask, "h2h_team1_win_pct_before"], errors="coerce"
            )
        )
    for column in (
        "h2h_team1_win_pct_5_strict_before",
        "h2h_team1_win_pct_10_strict_before",
        "h2h_team1_win_pct_3m_strict_before",
        "h2h_team1_win_pct_2y_strict_before",
        "h2h_team1_win_pct_5y_strict_before",
    ):
        if column in out.columns:
            out.loc[mask, column] = 1.0 - pd.to_numeric(
                out.loc[mask, column], errors="coerce"
            )
    if "elo_diff_before" in out.columns:
        out.loc[mask, "elo_diff_before"] = -pd.to_numeric(
            out.loc[mask, "elo_diff_before"], errors="coerce"
        )
    for column in ("toss_win_team1", "toss_bat_team1"):
        if column in out.columns:
            out.loc[mask, column] = (
                1.0 - pd.to_numeric(out.loc[mask, column], errors="coerce")
            )
    out["team1_batted_first"] = bool(target_innings == 1)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regular-csv", type=Path, default=REGULAR_PATH)
    parser.add_argument("--hundred-csv", type=Path, default=HUNDRED_PATH)
    parser.add_argument(
        "--train", action="store_true",
        help="Explicitly train isolated candidates; without this flag, audit only.",
    )
    args = parser.parse_args()

    datasets = {"regular": args.regular_csv, "hundred": args.hundred_csv}
    loaded = {}
    for label, path in datasets.items():
        df = load_and_validate(path, label)
        validate_feature_schema(df, label)
        loaded[label] = df
        pre = feature_columns(df, False, label)
        post = feature_columns(df, True, label)
        train, validation, test, _, _ = chronological_train_validation_test_split(df)
        print(
            f"{label}: rows={len(df)}; pre-toss={len(pre)}; post-toss={len(post)}; "
            f"train/validation/test={len(train)}/{len(validation)}/{len(test)}; "
            f"date_range={df['_parsed_date'].min().date()}.."
            f"{df['_parsed_date'].max().date()}; "
            f"missing_pre_toss_cells={int(df[pre].isna().sum().sum())}"
        )
        for group_label, group_df in iter_training_groups(df, label):
            g_train, g_validation, g_test, _, _ = (
                chronological_train_validation_test_split(group_df)
            )
            print(
                f"{group_label}: rows={len(group_df)}; "
                f"train/validation/test={len(g_train)}/{len(g_validation)}/{len(g_test)}"
            )

    if not args.train:
        print("READINESS ONLY: no model fit and no candidate artifacts written.")
        return

    for label, df in loaded.items():
        for group_label, group_df in iter_training_groups(df, label):
            for stage, post_toss in (("pre_toss", False), ("post_toss", True)):
                columns = [
                    c for c in feature_columns(df, post_toss, label)
                    if c != "gender" and group_df[c].nunique(dropna=False) > 1
                ]
                evaluate_and_save(group_df.copy(), group_label, stage, columns)
    print(
        "\nALL FORMAT/GENDER-SCOPED AND POOLED REGULAR WINNER CANDIDATES TRAINED. "
        "PRODUCTION FILES WERE NOT TOUCHED."
    )




if __name__ == "__main__":
    main()
