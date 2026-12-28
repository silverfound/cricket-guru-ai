"""Train isolated LightGBM candidates from finalized match-ready datasets.

This module never writes to models/ and never downloads/rebuilds Cricsheet data.
Training is opt-in: run with --train. Without it, only input/readiness checks run.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

REGULAR_PATH = Path("data/model_ready/regular/match_winner_model_ready_v4.csv")
HUNDRED_PATH = Path("data/model_ready/hundred/hundred_match_model_ready_v2.csv")
OUTPUT_ROOT = Path("artifacts/candidates/finalized-lightgbm")

PRE_TOSS_FEATURES = [
    "format", "gender", "competition", "event_name", "team1", "team2",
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
    "toss_choice_win_pct_before",
]
POST_TOSS_FEATURES = [
    "toss_win_team1", "toss_decision", "team1_batted_first",
    "toss_winner_batted_first", "toss_bat_team1",
]
FORBIDDEN_FEATURES = {
    "winner", "batting_team", "bowling_team", "first_innings_runs",
    "first_innings_wickets", "first_innings_balls", "first_innings_run_rate",
    "second_innings_runs", "second_innings_wickets", "second_innings_balls",
    "second_innings_run_rate", "first_innings_powerplay_runs",
    "first_innings_powerplay_wickets", "second_innings_powerplay_runs",
    "second_innings_powerplay_wickets", "outcome_by_runs",
    "outcome_by_wickets", "outcome_method", "player_of_match",
}
CATEGORICAL_FEATURES = {
    "format", "gender", "competition", "event_name", "team1", "team2",
    "venue", "source_city", "toss_decision",
}


def recency_weight(date_values: Iterable) -> np.ndarray:
    """Preserve the existing engine's 2023+ / 2020+ recency weights."""
    years = pd.to_datetime(pd.Series(date_values), errors="coerce").dt.year
    return np.select([years >= 2023, years >= 2020], [3.5, 2.0], default=1.0)


def load_and_validate(path: Path, label: str) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(
            f"{label} dataset missing: {path}. Stage the audited model-ready CSV first."
        )
    df = pd.read_csv(path)
    required = {"match_id", "date", "team1", "team2", "winner"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{label}: required columns missing: {missing}")
    if df["match_id"].isna().any() or df["match_id"].duplicated().any():
        raise ValueError(f"{label}: match_id is missing or duplicated.")
    dates = pd.to_datetime(df["date"], errors="coerce")
    if dates.isna().any():
        raise ValueError(f"{label}: date contains invalid/missing values.")
    valid_winner = df["winner"].notna() & (
        df["winner"].eq(df["team1"]) | df["winner"].eq(df["team2"])
    )
    if not valid_winner.all():
        raise ValueError(f"{label}: winner is missing or outside team1/team2.")
    if df.columns.duplicated().any():
        raise ValueError(f"{label}: duplicate column names.")
    df = df.copy()
    df["_parsed_date"] = dates
    df["target_team1_won"] = df["winner"].eq(df["team1"]).astype("int8")
    df = df.sort_values(["_parsed_date", "match_id"], kind="mergesort").reset_index(drop=True)
    return df


def feature_columns(df: pd.DataFrame, post_toss: bool) -> list[str]:
    selected = PRE_TOSS_FEATURES + (POST_TOSS_FEATURES if post_toss else [])
    cols = [c for c in selected if c in df.columns]
    forbidden = sorted(set(cols) & FORBIDDEN_FEATURES)
    if forbidden:
        raise ValueError(f"Forbidden post-match/target fields selected: {forbidden}")
    if not cols:
        raise ValueError("No eligible model features found.")
    return cols


def chronological_split(df: pd.DataFrame, train_fraction: float = 0.80):
    """80/20 chronological row boundary; keep every date wholly on one side."""
    if not 0.5 <= train_fraction < 1.0:
        raise ValueError("train_fraction must be between 0.5 and 1.0.")
    boundary_index = min(max(1, int(len(df) * train_fraction)), len(df) - 1)
    cutoff_date = df.iloc[boundary_index]["_parsed_date"]
    train = df[df["_parsed_date"] < cutoff_date].copy()
    test = df[df["_parsed_date"] >= cutoff_date].copy()
    if train.empty or test.empty:
        raise ValueError("Chronological split produced an empty partition.")
    if train["_parsed_date"].max() >= test["_parsed_date"].min():
        raise AssertionError("Chronological split overlaps dates.")
    return train, test, cutoff_date


def prepare_matrix(train: pd.DataFrame, other: pd.DataFrame, columns: list[str]):
    """Fit category vocabulary on train only; unseen test categories become missing."""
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


def evaluate_and_save(df: pd.DataFrame, dataset: str, stage: str, columns: list[str]):
    import lightgbm as lgb
    from sklearn.metrics import accuracy_score, roc_auc_score, log_loss, brier_score_loss

    train, test, cutoff = chronological_split(df)
    x_train, x_test, cat_cols = prepare_matrix(train, test, columns)
    y_train = train["target_team1_won"]
    y_test = test["target_team1_won"]

    # Preserve the existing LightGBM engine's speed/settings.
    model = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1,
        verbose=-1,
    )
    model.fit(
        x_train, y_train,
        sample_weight=recency_weight(train["_parsed_date"]),
        eval_set=[(x_test, y_test)],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
        categorical_feature=cat_cols,
    )

    probabilities = model.predict_proba(x_test)[:, 1]
    predictions = (probabilities >= 0.5).astype("int8")
    metrics = {
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "train_last_date": str(train["_parsed_date"].max().date()),
        "test_first_date": str(test["_parsed_date"].min().date()),
        "cutoff_date": str(pd.Timestamp(cutoff).date()),
        "accuracy": float(accuracy_score(y_test, predictions)),
        "log_loss": float(log_loss(y_test, probabilities, labels=[0, 1])),
        "brier": float(brier_score_loss(y_test, probabilities)),
        "auc": (
            float(roc_auc_score(y_test, probabilities))
            if y_test.nunique() == 2 else None
        ),
        "best_iteration": int(model.best_iteration_ or 350),
        "features": columns,
        "categorical_features": cat_cols,
    }

    # Refit on all rows using the selected iteration, but save only under candidate/.
    x_all, _, all_cat_cols = prepare_matrix(df, df, columns)
    final_model = lgb.LGBMClassifier(
        n_estimators=max(50, model.best_iteration_ or 200),
        learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42,
        n_jobs=1, verbose=-1,
    )
    final_model.fit(
        x_all, df["target_team1_won"],
        sample_weight=recency_weight(df["_parsed_date"]),
        categorical_feature=all_cat_cols,
    )

    out_dir = OUTPUT_ROOT / dataset / stage
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "candidate_model.pkl").open("wb") as handle:
        pickle.dump(final_model, handle)
    with (out_dir / "metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metrics, handle, indent=2)
    print(f"{dataset}/{stage}: saved isolated candidate to {out_dir}")
    print(json.dumps(metrics, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regular-csv", type=Path, default=REGULAR_PATH)
    parser.add_argument("--hundred-csv", type=Path, default=HUNDRED_PATH)
    parser.add_argument(
        "--train", action="store_true",
        help="Explicitly run candidate training; without this flag, audit only.",
    )
    args = parser.parse_args()

    datasets = {
        "regular": args.regular_csv,
        "hundred": args.hundred_csv,
    }
    loaded = {}
    for label, path in datasets.items():
        df = load_and_validate(path, label)
        loaded[label] = df
        print(
            f"{label}: rows={len(df)}; pre-toss={len(feature_columns(df, False))}; "
            f"post-toss={len(feature_columns(df, True))}; "
            f"date_range={df['_parsed_date'].min().date()}..{df['_parsed_date'].max().date()}"
        )
        if label == "hundred":
            missing = [c for c in PRE_TOSS_FEATURES if c not in df.columns]
            print(f"hundred: unavailable regular pre-toss fields={missing}")

    if not args.train:
        print("READINESS ONLY: no model fit, no artifact written. Pass --train to train candidates.")
        return

    for label, df in loaded.items():
        evaluate_and_save(df, label, "pre_toss", feature_columns(df, False))
        evaluate_and_save(df, label, "post_toss", feature_columns(df, True))


if __name__ == "__main__":
    main()
