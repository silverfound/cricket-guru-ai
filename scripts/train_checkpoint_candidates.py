"""Train isolated The Hundred checkpoint win-probability and score-state models."""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.train_finalized_candidate import recency_weight

DATA_PATH = Path("data/finalized/hundred_checkpoint_states_final.csv")
OUTPUT_ROOT = Path("artifacts/candidates/checkpoint/hundred")
CATEGORICAL = ["venue", "competition", "event_name", "batting_team", "bowling_team"]
NUMERIC = [
    "checkpoint_balls", "score", "wickets", "balls_remaining",
    "run_rate", "target", "runs_to_target",
]
FORBIDDEN = {
    "winner", "batting_team_won", "innings_final_score", "innings_final_wickets",
    "future_runs", "future_wickets", "player_of_match", "outcome_method",
}


def parse_binary_target(values: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(values):
        return values.astype("int8")
    normalized = values.astype("string").str.strip().str.lower()
    mapping = {"true": 1, "1": 1, "yes": 1, "false": 0, "0": 0, "no": 0}
    parsed = normalized.map(mapping)
    if parsed.isna().any():
        raise ValueError("batting_team_won contains values other than true/false.")
    return parsed.astype("int8")


def checkpoint_feature_columns(df: pd.DataFrame) -> list[str]:
    columns = [c for c in CATEGORICAL + NUMERIC if c in df.columns]
    forbidden = sorted(set(columns) & FORBIDDEN)
    if forbidden:
        raise ValueError(f"Post-match/target fields selected as checkpoint features: {forbidden}")
    if not columns:
        raise ValueError("No checkpoint model features found.")
    return columns


def load_checkpoint_states(path: Path = DATA_PATH) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Hundred checkpoint state dataset missing: {path}")
    df = pd.read_csv(path)
    required = {
        "match_id", "date", "gender", "venue", "competition", "event_name",
        "innings", "batting_team", "bowling_team", "batting_team_won",
        "checkpoint_balls", "score", "wickets", "balls_remaining", "run_rate",
        "target", "runs_to_target", "future_runs", "future_wickets",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Hundred checkpoint schema missing columns: {missing}")
    if df["match_id"].isna().any() or df["match_id"].astype("string").str.strip().eq("").any():
        raise ValueError("Checkpoint rows contain missing match_id.")
    df = df.copy()
    df["match_id"] = df["match_id"].astype("string")
    df["_parsed_date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["_parsed_date"].isna().any():
        raise ValueError("Checkpoint rows contain invalid dates.")
    if df.duplicated(["match_id", "innings", "checkpoint_balls"]).any():
        raise ValueError("Duplicate match/innings/checkpoint rows found.")
    df["innings"] = pd.to_numeric(df["innings"], errors="coerce").astype("Int64")
    if not df["innings"].isin([1, 2]).all():
        raise ValueError("Checkpoint innings must be 1 or 2.")
    df["checkpoint_balls"] = pd.to_numeric(df["checkpoint_balls"], errors="coerce")
    if not df["checkpoint_balls"].isin([25, 50, 75, 100]).all():
        raise ValueError("Hundred checkpoints must be 25/50/75/100 legal balls.")
    df["batting_team_won"] = parse_binary_target(df["batting_team_won"])
    for column in NUMERIC + ["future_runs", "future_wickets"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    if df[["future_runs", "future_wickets"]].isna().any().any():
        raise ValueError("Checkpoint future-run/wicket targets contain missing values.")
    if (df[["future_runs", "future_wickets"]] < 0).any().any():
        raise ValueError("Checkpoint future-run/wicket targets cannot be negative.")
    for column in ["gender", "venue", "competition", "event_name", "batting_team", "bowling_team"]:
        if df[column].isna().any() or df[column].astype("string").str.strip().eq("").any():
            raise ValueError(f"Checkpoint identity field {column} is missing.")
    return df.sort_values(
        ["_parsed_date", "match_id", "innings", "checkpoint_balls"],
        kind="mergesort",
    ).reset_index(drop=True)


def chronological_state_split(df: pd.DataFrame, fraction: float):
    if not 0.5 <= fraction < 1:
        raise ValueError("Split fraction must be in [0.5, 1).")
    boundary = min(max(1, int(len(df) * fraction)), len(df) - 1)
    cutoff = df.iloc[boundary]["_parsed_date"]
    earlier = df[df["_parsed_date"] < cutoff].copy()
    later = df[df["_parsed_date"] >= cutoff].copy()
    if earlier.empty or later.empty:
        raise ValueError("Chronological checkpoint split produced an empty partition.")
    if earlier["_parsed_date"].max() >= later["_parsed_date"].min():
        raise AssertionError("Checkpoint split overlaps dates.")
    if set(earlier["match_id"]) & set(later["match_id"]):
        raise AssertionError("A match was split across checkpoint partitions.")
    return earlier, later, cutoff


def chronological_state_train_validation_test(df: pd.DataFrame):
    train_validation, test, test_cutoff = chronological_state_split(df, 0.80)
    train, validation, validation_cutoff = chronological_state_split(train_validation, 0.85)
    for name, part in (("train", train), ("validation", validation), ("test", test)):
        if part["batting_team_won"].nunique() < 2:
            raise ValueError(f"Checkpoint {name} partition contains only one target class.")
    return train, validation, test, validation_cutoff, test_cutoff


def prepare_state_matrix(train: pd.DataFrame, other: pd.DataFrame, columns: list[str]):
    x_train = train[columns].copy()
    x_other = other[columns].copy()
    cat_cols = [c for c in columns if c in CATEGORICAL]
    for column in cat_cols:
        categories = pd.Index(x_train[column].dropna().astype(str).unique())
        x_train[column] = pd.Categorical(x_train[column].astype("string"), categories=categories)
        x_other[column] = pd.Categorical(x_other[column].astype("string"), categories=categories)
    for column in columns:
        if column not in cat_cols:
            x_train[column] = pd.to_numeric(x_train[column], errors="coerce")
            x_other[column] = pd.to_numeric(x_other[column], errors="coerce")
    return x_train, x_other, cat_cols


def metric_classification(actual, probabilities):
    from sklearn.metrics import accuracy_score, roc_auc_score, log_loss, brier_score_loss
    predicted = (np.asarray(probabilities) >= 0.5).astype("int8")
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "log_loss": float(log_loss(actual, probabilities, labels=[0, 1])),
        "brier": float(brier_score_loss(actual, probabilities)),
        "auc": float(roc_auc_score(actual, probabilities)) if len(np.unique(actual)) == 2 else None,
    }


def metric_regression(actual, predictions):
    from sklearn.metrics import mean_absolute_error, mean_squared_error
    predictions = np.asarray(predictions, dtype=float)
    return {
        "mae": float(mean_absolute_error(actual, predictions)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predictions))),
        "mean_error": float(np.mean(predictions - np.asarray(actual, dtype=float))),
    }


def fit_classifier(train, validation, test, columns, gender, innings):
    import lightgbm as lgb
    y_train = train["batting_team_won"]
    y_validation = validation["batting_team_won"]
    x_train, x_validation, cat_cols = prepare_state_matrix(train, validation, columns)
    model = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
    )
    model.fit(
        x_train, y_train,
        sample_weight=recency_weight(train["_parsed_date"]),
        eval_set=[(x_validation, y_validation)],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
        categorical_feature=cat_cols,
    )
    best_iteration = int(model.best_iteration_ or 350)
    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id", "checkpoint_balls"], kind="mergesort"
    )
    x_development, x_test = prepare_state_matrix(development, test, columns)[:2]
    final_model = lgb.LGBMClassifier(
        n_estimators=max(1, best_iteration), learning_rate=0.04, max_depth=6,
        num_leaves=31, subsample=0.8, colsample_bytree=0.8,
        random_state=42, n_jobs=1, verbose=-1,
    )
    final_model.fit(
        x_development, development["batting_team_won"],
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=cat_cols,
    )
    probabilities = final_model.predict_proba(x_test)[:, 1]
    baseline_p = float(development["batting_team_won"].mean())
    metrics = {
        "task": "batting_team_win_probability",
        "gender": gender,
        "innings": int(innings),
        "rows": {"train": len(train), "validation": len(validation), "test": len(test)},
        "features": columns,
        "best_iteration": best_iteration,
        "holdout": metric_classification(test["batting_team_won"], probabilities),
        "baseline_holdout": metric_classification(
            test["batting_team_won"], np.full(len(test), baseline_p)
        ),
        "test_start": str(test["_parsed_date"].min().date()),
        "test_end": str(test["_parsed_date"].max().date()),
    }
    save_model(final_model, metrics, gender, innings, "win_probability")
    return metrics


def fit_regressor(train, validation, test, columns, gender, innings, target):
    import lightgbm as lgb
    y_train = train[target]
    y_validation = validation[target]
    x_train, x_validation, cat_cols = prepare_state_matrix(train, validation, columns)
    model = lgb.LGBMRegressor(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1,
        objective="regression_l1", verbose=-1,
    )
    model.fit(
        x_train, y_train,
        sample_weight=recency_weight(train["_parsed_date"]),
        eval_set=[(x_validation, y_validation)],
        eval_metric="l1",
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
        categorical_feature=cat_cols,
    )
    best_iteration = int(model.best_iteration_ or 350)
    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id", "checkpoint_balls"], kind="mergesort"
    )
    x_development, x_test = prepare_state_matrix(development, test, columns)[:2]
    final_model = lgb.LGBMRegressor(
        n_estimators=max(1, best_iteration), learning_rate=0.04, max_depth=6,
        num_leaves=31, subsample=0.8, colsample_bytree=0.8,
        random_state=42, n_jobs=1, objective="regression_l1", verbose=-1,
    )
    final_model.fit(
        x_development, development[target],
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=cat_cols,
    )
    predictions = final_model.predict(x_test)
    baseline_value = float(development[target].mean())
    metrics = {
        "task": target,
        "gender": gender,
        "innings": int(innings),
        "rows": {"train": len(train), "validation": len(validation), "test": len(test)},
        "features": columns,
        "best_iteration": best_iteration,
        "holdout": metric_regression(test[target], predictions),
        "baseline_holdout": metric_regression(
            test[target], np.full(len(test), baseline_value)
        ),
        "test_start": str(test["_parsed_date"].min().date()),
        "test_end": str(test["_parsed_date"].max().date()),
    }
    save_model(final_model, metrics, gender, innings, target)
    return metrics


def save_model(model, metrics, gender, innings, task):
    out_dir = OUTPUT_ROOT / str(gender).lower() / f"innings_{int(innings)}" / task
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "candidate_model.pkl").open("wb") as handle:
        pickle.dump(model, handle)
    with (out_dir / "metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metrics, handle, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DATA_PATH)
    parser.add_argument("--train", action="store_true")
    args = parser.parse_args()
    df = load_checkpoint_states(args.csv)
    columns = checkpoint_feature_columns(df)
    groups = []
    for (gender, innings), group in df.groupby(["gender", "innings"], sort=True):
        train, validation, test, _, _ = chronological_state_train_validation_test(group)
        label = f"{gender}/innings_{int(innings)}"
        groups.append((gender, int(innings), group, train, validation, test))
        print(
            f"{label}: rows={len(group)}; train/validation/test="
            f"{len(train)}/{len(validation)}/{len(test)}; "
            f"features={len(columns)}; checkpoints={sorted(group['checkpoint_balls'].unique().tolist())}"
        )
    if not args.train:
        print("CHECKPOINT READINESS ONLY: no model fit and no candidate artifacts written.")
        return
    for gender, innings, group, train, validation, test in groups:
        group_columns = [c for c in columns if group[c].nunique(dropna=False) > 1]
        if not group_columns:
            raise ValueError(f"No varying checkpoint features for {gender}/innings_{innings}.")
        win = fit_classifier(train, validation, test, group_columns, gender, innings)
        runs = fit_regressor(train, validation, test, group_columns, gender, innings, "future_runs")
        wickets = fit_regressor(train, validation, test, group_columns, gender, innings, "future_wickets")
        print(json.dumps({"win": win, "future_runs": runs, "future_wickets": wickets}, indent=2))
    print("ALL HUNDRED CHECKPOINT CANDIDATES TRAINED; production models untouched.")


if __name__ == "__main__":
    main()
