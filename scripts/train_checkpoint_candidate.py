"""Train isolated checkpoint win-probability and remaining-runs candidates.

Hundred checkpoint rows are already finalized in data/finalized/. Regular ODI,
T20I and league checkpoint rows can be added at
data/finalized/regular_checkpoint_states_final.csv after a one-time Cricsheet
state extraction. All splits are date-based and keep every row from a match date
in one partition. Outputs never touch production models/.
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.train_finalized_candidate import chronological_split, recency_weight

HUNDRED_PATH = Path("data/finalized/hundred_checkpoint_states_final.csv")
REGULAR_PATH = Path("data/finalized/regular_checkpoint_states_final.csv")
OUTPUT_ROOT = Path("artifacts/candidates/checkpoint-models")

CATEGORICAL = [
    "format", "gender", "venue", "competition", "event_name",
    "batting_team", "bowling_team",
]
NUMERIC = [
    "innings", "checkpoint_balls", "score", "wickets", "balls_remaining",
    "run_rate", "target", "runs_to_target",
]
FORBIDDEN = {
    "match_id", "date", "winner", "batting_team_won",
    "innings_final_score", "innings_final_wickets", "future_runs", "future_wickets",
    "runs_to_target_actual", "outcome_method",
}


def prepare_checkpoint_matrix(train, other):
    x_train = train[CATEGORICAL + NUMERIC].copy()
    x_other = other[CATEGORICAL + NUMERIC].copy()
    cat_cols = [c for c in CATEGORICAL if c in x_train.columns]
    for col in cat_cols:
        categories = pd.Index(x_train[col].dropna().astype(str).unique())
        x_train[col] = pd.Categorical(x_train[col].astype("string"), categories=categories)
        x_other[col] = pd.Categorical(x_other[col].astype("string"), categories=categories)
    for col in NUMERIC:
        x_train[col] = pd.to_numeric(x_train[col], errors="coerce")
        x_other[col] = pd.to_numeric(x_other[col], errors="coerce")
    return x_train, x_other, cat_cols


def load_checkpoint_states(path, expected_format=None):
    if not path.is_file():
        raise FileNotFoundError(f"Checkpoint-state dataset missing: {path}")
    df = pd.read_csv(path)
    if expected_format == "THE_HUNDRED" and "format" not in df.columns:
        df["format"] = "THE_HUNDRED"
    required = {
        "match_id", "date", "format", "gender", "venue", "competition", "event_name",
        "innings", "batting_team", "bowling_team", "checkpoint_balls",
        "score", "wickets", "balls_remaining", "run_rate",
        "batting_team_won", "future_runs", "future_wickets",
    }
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{path}: missing checkpoint columns: {missing}")
    if df.columns.duplicated().any():
        raise ValueError(f"{path}: duplicate columns.")
    df = df.copy()
    df["_parsed_date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["_parsed_date"].isna().any():
        raise ValueError(f"{path}: invalid checkpoint dates.")
    if df[["match_id", "gender", "venue", "competition", "event_name", "batting_team", "bowling_team"]].isna().any().any():
        raise ValueError(f"{path}: missing match identity.")
    if df["match_id"].astype("string").str.strip().eq("").any():
        raise ValueError(f"{path}: blank match_id.")
    if df.groupby("match_id")["_parsed_date"].nunique().gt(1).any():
        raise ValueError(f"{path}: one match_id has multiple dates.")
    for col in ["innings", "checkpoint_balls", "score", "wickets", "balls_remaining",
                "run_rate", "target", "runs_to_target", "future_runs", "future_wickets"]:
        if col not in df.columns:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["batting_team_won"] = (
        df["batting_team_won"].astype(str).str.strip().str.lower()
        .map({"true": 1, "false": 0, "1": 1, "0": 0})
    )
    if df["batting_team_won"].isna().any():
        raise ValueError(f"{path}: invalid batting_team_won labels.")
    if df["innings"].isna().any() or not df["innings"].isin([1, 2]).all():
        raise ValueError(f"{path}: innings must be 1 or 2.")
    if df[["future_runs", "future_wickets"]].isna().any().any():
        raise ValueError(f"{path}: future-run/wicket targets are missing.")
    if (df[["future_runs", "future_wickets"]] < 0).any().any():
        raise ValueError(f"{path}: future-run/wicket targets cannot be negative.")
    if df.duplicated(["match_id", "innings", "checkpoint_balls"]).any():
        raise ValueError(f"{path}: duplicate match/innings/checkpoint rows.")
    if (df["checkpoint_balls"] <= 0).any():
        raise ValueError(f"{path}: checkpoint_balls must be positive.")
    return df.sort_values(["_parsed_date", "match_id", "innings", "checkpoint_balls"]).reset_index(drop=True)


def chronological_checkpoint_split(df):
    train_val, test, test_cutoff = chronological_split(df, 0.80)
    train, validation, validation_cutoff = chronological_split(train_val, 0.85)
    if train["_parsed_date"].max() >= validation["_parsed_date"].min():
        raise AssertionError("Checkpoint train/validation date leakage.")
    if validation["_parsed_date"].max() >= test["_parsed_date"].min():
        raise AssertionError("Checkpoint validation/test date leakage.")
    # A match must never cross a partition, even if source dates were malformed.
    ids = [set(x["match_id"]) for x in (train, validation, test)]
    if ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2]:
        raise AssertionError("A checkpoint match crosses chronological partitions.")
    return train, validation, test, validation_cutoff, test_cutoff


def _fit_group(group, group_name, train_models):
    import lightgbm as lgb
    from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    if len(group) < 120:
        raise ValueError(f"{group_name}: only {len(group)} checkpoint states; minimum 120.")
    train, validation, test, val_cutoff, test_cutoff = chronological_checkpoint_split(group)
    x_train, x_val, cat_cols = prepare_checkpoint_matrix(train, validation)
    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id", "innings", "checkpoint_balls"], kind="mergesort"
    )
    x_dev, _, dev_cat_cols = prepare_checkpoint_matrix(development, development)
    _, x_test, _ = prepare_checkpoint_matrix(development, test)

    report = {
        "group": group_name,
        "rows": int(len(group)),
        "matches": int(group["match_id"].nunique()),
        "train_rows": int(len(train)),
        "validation_rows": int(len(validation)),
        "test_rows": int(len(test)),
        "train_last_date": str(train["_parsed_date"].max().date()),
        "validation_first_date": str(validation["_parsed_date"].min().date()),
        "test_first_date": str(test["_parsed_date"].min().date()),
        "validation_cutoff": str(pd.Timestamp(val_cutoff).date()),
        "test_cutoff": str(pd.Timestamp(test_cutoff).date()),
        "features": CATEGORICAL + NUMERIC,
        "by_checkpoint": {},
        "by_innings": {},
        "models": {},
    }

    classifier = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
    )
    classifier.fit(
        x_train, train["batting_team_won"].astype(int),
        sample_weight=recency_weight(train["_parsed_date"]),
        eval_set=[(x_val, validation["batting_team_won"].astype(int))],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
        categorical_feature=cat_cols,
    )
    best = int(classifier.best_iteration_ or 350)
    final_classifier = lgb.LGBMClassifier(
        n_estimators=max(1, best), learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
    )
    final_classifier.fit(
        x_dev, development["batting_team_won"].astype(int),
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=dev_cat_cols,
    )
    probability = final_classifier.predict_proba(x_test)[:, 1]
    pred = (probability >= 0.5).astype(int)
    actual = test["batting_team_won"].astype(int)
    report["models"]["batting_team_win_probability"] = {
        "best_iteration": best,
        "holdout": {
            "accuracy": float(accuracy_score(actual, pred)),
            "log_loss": float(log_loss(actual, probability, labels=[0, 1])),
            "brier": float(brier_score_loss(actual, probability)),
            "auc": (float(roc_auc_score(actual, probability)) if actual.nunique() == 2 else None),
        },
    }
    final_reg_models = {}

    for target in ("future_runs", "future_wickets"):
        usable_train = train[target].notna()
        usable_val = validation[target].notna()
        usable_dev = development[target].notna()
        usable_test = test[target].notna()
        if min(int(usable_train.sum()), int(usable_val.sum()), int(usable_test.sum())) < 30:
            raise ValueError(f"{group_name}/{target}: insufficient non-null train/validation/test rows.")
        reg = lgb.LGBMRegressor(
            objective="regression_l1", n_estimators=350, learning_rate=0.04,
            max_depth=6, num_leaves=31, subsample=0.8, colsample_bytree=0.8,
            random_state=42, n_jobs=1, verbose=-1,
        )
        reg.fit(
            x_train.loc[usable_train], train.loc[usable_train, target].astype(float),
            sample_weight=recency_weight(train.loc[usable_train, "_parsed_date"]),
            eval_set=[(x_val.loc[usable_val], validation.loc[usable_val, target].astype(float))],
            eval_metric="l1",
            callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)],
            categorical_feature=cat_cols,
        )
        best_reg = int(reg.best_iteration_ or 350)
        final_reg = lgb.LGBMRegressor(
            objective="regression_l1", n_estimators=max(1, best_reg),
            learning_rate=0.04, max_depth=6, num_leaves=31,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
            n_jobs=1, verbose=-1,
        )
        final_reg.fit(
            x_dev.loc[usable_dev], development.loc[usable_dev, target].astype(float),
            sample_weight=recency_weight(development.loc[usable_dev, "_parsed_date"]),
            categorical_feature=dev_cat_cols,
        )
        p = np.maximum(0.0, final_reg.predict(x_test.loc[usable_test]))
        y = test.loc[usable_test, target].astype(float)
        baseline = np.full(len(y), float(development.loc[usable_dev, target].mean()))
        final_reg_models[target] = final_reg
        report["models"][target] = {
            "best_iteration": best_reg,
            "holdout": {
                "mae": float(mean_absolute_error(y, p)),
                "rmse": float(np.sqrt(mean_squared_error(y, p))),
                "baseline_mae": float(mean_absolute_error(y, baseline)),
                "baseline_rmse": float(np.sqrt(mean_squared_error(y, baseline))),
            },
        }

    for key, frame in (
        ("by_checkpoint", test.groupby("checkpoint_balls", dropna=False)),
        ("by_innings", test.groupby("innings", dropna=False)),
    ):
        for value, part in frame:
            report[key][str(value)] = {
                "rows": int(len(part)),
                "matches": int(part["match_id"].nunique()),
                "batting_team_win_rate": float(part["batting_team_won"].mean()),
                "future_runs_mae_baseline": float(
                    mean_absolute_error(
                        part["future_runs"].dropna(),
                        np.full(part["future_runs"].notna().sum(),
                                float(development["future_runs"].mean()))
                    )
                ) if part["future_runs"].notna().any() else None,
            }

    if train_models:
        out = OUTPUT_ROOT / group_name
        out.mkdir(parents=True, exist_ok=True)
        for name, model in [
            ("batting_team_win_probability", final_classifier),
            *final_reg_models.items(),
        ]:
            with (out / f"{name}.pkl").open("wb") as handle:
                pickle.dump(model, handle)
        (out / "metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hundred-csv", type=Path, default=HUNDRED_PATH)
    parser.add_argument("--regular-csv", type=Path, default=REGULAR_PATH)
    parser.add_argument("--train", action="store_true")
    args = parser.parse_args()

    datasets = []
    hundred = load_checkpoint_states(args.hundred_csv, "THE_HUNDRED")
    allowed_hundred = {25, 50, 75, 100}
    if not set(hundred["checkpoint_balls"].astype(int)).issubset(allowed_hundred):
        raise ValueError("Hundred data contains checkpoints outside 25/50/75/100 legal balls.")
    if set(hundred["checkpoint_balls"].astype(int)) != allowed_hundred:
        raise ValueError("Hundred dataset is missing one or more required checkpoints.")
    datasets.append(("hundred", hundred))

    if args.regular_csv.is_file():
        regular = load_checkpoint_states(args.regular_csv)
        required_by_format = {
            "ODI": {60, 120, 180, 240, 300},
            "T20I": {36, 60, 90, 120},
            "T20_LEAGUE": {36, 60, 90, 120},
        }
        for fmt, expected in required_by_format.items():
            rows = regular.loc[regular["format"].astype(str).eq(fmt)]
            actual = set(rows["checkpoint_balls"].astype(int))
            if rows.empty or not expected.issubset(actual) or not actual.issubset(expected):
                raise ValueError(
                    f"Regular checkpoint dataset has invalid/missing {fmt} checkpoints; "
                    f"expected={sorted(expected)} actual={sorted(actual)}"
                )
        datasets.append(("regular", regular))
    else:
        print(f"REGULAR_CHECKPOINT_DATA_MISSING: {args.regular_csv}")

    reports = []
    for dataset_name, frame in datasets:
        group_cols = ["gender"] if dataset_name == "hundred" else ["format", "gender"]
        for key, group in frame.groupby(group_cols, sort=True):
            parts = key if isinstance(key, tuple) else (key,)
            label = dataset_name + "_" + "_".join(str(x).lower() for x in parts)
            if not args.train:
                train, validation, test, _, _ = chronological_checkpoint_split(group)
                print(
                    f"{label}: states={len(group)}; matches={group['match_id'].nunique()}; "
                    f"train/validation/test={len(train)}/{len(validation)}/{len(test)}"
                )
                continue
            report = _fit_group(group.copy(), label, True)
            reports.append(report)
            print(
                f"{label}: states={report['rows']}; matches={report['matches']}; "
                f"win_accuracy={report['models']['batting_team_win_probability']['holdout']['accuracy']:.4f}; "
                f"future_runs_MAE={report['models']['future_runs']['holdout']['mae']:.3f}"
            )
    if args.train:
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        (OUTPUT_ROOT / "training_report.json").write_text(
            json.dumps(reports, indent=2), encoding="utf-8"
        )
    else:
        print("CHECKPOINT READINESS ONLY: no model fit and no candidate artifacts written.")
    print(f"Checkpoint datasets evaluated: {len(datasets)}; regular_ready={args.regular_csv.is_file()}")


if __name__ == "__main__":
    main()
