"""Train isolated LightGBM innings-score candidates from audited match rows.

Pre-toss and post-toss first-innings forecasts are separate. Second-innings
forecast may use the completed first-innings total because it is known at
chase start. No current-match result or future field is used as a predictor.
All outputs stay under artifacts/candidates/score-forecast/.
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

from scripts.train_finalized_candidate import (
    REGULAR_PATH, HUNDRED_PATH, OUTPUT_ROOT,
    load_and_validate, feature_columns, prepare_matrix, prepare_holdout_matrix,
    chronological_split, recency_weight, orient_to_first_batting_team,
)

SCORE_OUTPUT_ROOT = Path("artifacts/candidates/score-forecast")
TARGETS = {
    "first_innings_pre_toss": ("first_innings_runs", "pre_toss"),
    "first_innings_post_toss": ("first_innings_runs", "post_toss"),
    "second_innings_post_toss": ("second_innings_runs", "post_toss"),
}


def chronological_regression_split(df: pd.DataFrame):
    """Train/validation/final-test partitions with strict date boundaries."""
    train_validation, test, test_cutoff = chronological_split(df, 0.80)
    train, validation, validation_cutoff = chronological_split(train_validation, 0.85)
    if train["_parsed_date"].max() >= validation["_parsed_date"].min():
        raise AssertionError("Regression train/validation dates overlap.")
    if validation["_parsed_date"].max() >= test["_parsed_date"].min():
        raise AssertionError("Regression validation/test dates overlap.")
    if min(len(train), len(validation), len(test)) == 0:
        raise ValueError("Regression chronological split produced an empty partition.")
    return train, validation, test, validation_cutoff, test_cutoff


def _metrics(actual, predicted, baseline):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    baseline = np.asarray(baseline, dtype=float)
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "r2": float(r2_score(actual, predicted)) if len(actual) > 1 else None,
        "baseline_mae": float(mean_absolute_error(actual, baseline)),
        "baseline_rmse": float(np.sqrt(mean_squared_error(actual, baseline))),
    }


def _feature_list(df, dataset, stage, target):
    post_toss = stage == "post_toss"
    columns = feature_columns(df, post_toss, dataset)
    # First-innings runs are already known when the second innings begins.
    if target == "second_innings_runs":
        columns = list(dict.fromkeys(columns + ["first_innings_runs"]))
    if target in columns:
        raise ValueError(f"Score target leaked into features: {target}")
    return columns


def evaluate_score_candidate(df, dataset, group_label, target, stage, columns):
    import lightgbm as lgb

    work = df.copy()
    work[target] = pd.to_numeric(work[target], errors="coerce")
    work = work.loc[work[target].notna() & work[target].gt(0)].copy()
    if len(work) < 80:
        raise ValueError(
            f"{group_label}/{target}: only {len(work)} usable rows; "
            "minimum 80 required for a separate chronological evaluation."
        )
    if target == "second_innings_runs":
        first = pd.to_numeric(work["first_innings_runs"], errors="coerce")
        work = work.loc[first.notna() & first.gt(0)].copy()
    if len(work) < 80:
        raise ValueError(f"{group_label}/{target}: fewer than 80 rows after target validation.")

    train, validation, test, validation_cutoff, test_cutoff = chronological_regression_split(work)
    x_train, x_validation, cat_cols = prepare_matrix(train, validation, columns)
    y_train = train[target].astype(float)
    y_validation = validation[target].astype(float)

    model = lgb.LGBMRegressor(
        objective="regression_l1", n_estimators=350, learning_rate=0.04,
        max_depth=6, num_leaves=31, subsample=0.8, colsample_bytree=0.8,
        random_state=42, n_jobs=1, verbose=-1,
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
        ["_parsed_date", "match_id"], kind="mergesort"
    )
    x_development, _, development_cat_cols = prepare_matrix(
        development, development, columns
    )
    final_model = lgb.LGBMRegressor(
        objective="regression_l1", n_estimators=max(1, best_iteration),
        learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42,
        n_jobs=1, verbose=-1,
    )
    final_model.fit(
        x_development, development[target].astype(float),
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=development_cat_cols,
    )

    x_test = prepare_holdout_matrix(development, test, columns)
    predictions = np.maximum(0.0, final_model.predict(x_test))
    baseline_value = float(development[target].mean())
    baseline = np.full(len(test), baseline_value, dtype=float)
    metrics = {
        "dataset": dataset,
        "group": group_label,
        "target": target,
        "stage": stage,
        "rows_total": int(len(work)),
        "train_rows": int(len(train)),
        "validation_rows": int(len(validation)),
        "test_rows": int(len(test)),
        "train_last_date": str(train["_parsed_date"].max().date()),
        "validation_first_date": str(validation["_parsed_date"].min().date()),
        "validation_last_date": str(validation["_parsed_date"].max().date()),
        "test_first_date": str(test["_parsed_date"].min().date()),
        "validation_cutoff_date": str(pd.Timestamp(validation_cutoff).date()),
        "test_cutoff_date": str(pd.Timestamp(test_cutoff).date()),
        "best_iteration": best_iteration,
        "saved_estimators": int(final_model.n_estimators),
        "features": columns,
        "categorical_features": development_cat_cols,
        "holdout": _metrics(test[target], predictions, baseline),
        "baseline_mean_runs": baseline_value,
        "evaluation_protocol": "validation-selected iteration; final refit on train+validation; untouched chronological test",
        "team_orientation": "team1 is first-innings batting side; team2 is opponent",
        "target_availability": (
            "first innings complete; target available at chase start"
            if target == "second_innings_runs"
            else "match outcome only; not used as a feature"
        ),
    }
    out_dir = SCORE_OUTPUT_ROOT / group_label / stage
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "candidate_model.pkl").open("wb") as handle:
        pickle.dump(final_model, handle)
    (out_dir / "metadata.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(
        f"{group_label}/{stage}/{target}: MAE={metrics['holdout']['mae']:.3f}; "
        f"baseline_MAE={metrics['holdout']['baseline_mae']:.3f}; "
        f"RMSE={metrics['holdout']['rmse']:.3f}; trees={best_iteration}"
    )
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regular-csv", type=Path, default=REGULAR_PATH)
    parser.add_argument("--hundred-csv", type=Path, default=HUNDRED_PATH)
    parser.add_argument("--train", action="store_true")
    args = parser.parse_args()

    reports = []
    for dataset, path in (("regular", args.regular_csv), ("hundred", args.hundred_csv)):
        df = load_and_validate(path, dataset)
        groups = (
            df.groupby(["category", "gender"], sort=True)
            if dataset == "regular"
            else df.groupby(["gender"], sort=True)
        )
        for key, group in groups:
            # Consistent inference contract: team1 is the selected/actual first-innings
            # batting side; team2 is the opponent (and the chase side in innings two).
            group = orient_to_first_batting_team(group.copy())
            parts = key if isinstance(key, tuple) else (key,)
            group_label = dataset + "_" + "_".join(str(x).lower() for x in parts)
            for name, (target, stage) in TARGETS.items():
                columns = _feature_list(df, dataset, stage, target)
                valid = pd.to_numeric(group[target], errors="coerce").gt(0)
                usable = int(valid.sum())
                if target == "second_innings_runs":
                    usable = int((valid & pd.to_numeric(group["first_innings_runs"], errors="coerce").gt(0)).sum())
                print(
                    f"score-readiness {group_label}/{name}: usable_rows={usable}; "
                    f"features={len(columns)}"
                )
                if usable < 80:
                    raise ValueError(
                        f"{group_label}/{name}: {usable} usable rows; minimum 80 required. "
                        "Do not silently combine formats or genders."
                    )
                if args.train:
                    reports.append(
                        evaluate_score_candidate(
                            group.copy(), dataset, group_label, target, stage, columns
                        )
                    )
    if not args.train:
        print("SCORE READINESS ONLY: no model fit and no candidate artifacts written.")
        return
    SCORE_OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    (SCORE_OUTPUT_ROOT / "training_report.json").write_text(
        json.dumps(reports, indent=2), encoding="utf-8"
    )
    print(f"SCORE CANDIDATES TRAINED: {len(reports)} isolated score models.")


if __name__ == "__main__":
    main()
