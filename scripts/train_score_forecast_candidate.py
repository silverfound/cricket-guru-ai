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


def add_symmetric_team_features(df: pd.DataFrame) -> pd.DataFrame:
    """Create paired team context features alongside batting-side-oriented features."""
    out = df.copy()
    created = []
    for left in list(out.columns):
        if not left.startswith("team1_"):
            continue
        right = "team2_" + left[len("team1_"):]
        if right not in out.columns:
            continue
        a = pd.to_numeric(out[left], errors="coerce")
        b = pd.to_numeric(out[right], errors="coerce")
        suffix = left[len("team1_"):]
        mean_name = f"team_pair_{suffix}_mean"
        diff_name = f"team_pair_{suffix}_absdiff"
        out[mean_name] = (a + b) / 2.0
        out[diff_name] = (a - b).abs()
        created.extend([mean_name, diff_name])
    # Only Hundred's independently rebuilt strict-prior H2H is eligible here.
    if (
        "team1_prior_matches_before" in out.columns
        and "h2h_team1_win_pct_before" in out.columns
    ):
        out["h2h_imbalance_before"] = (
            pd.to_numeric(out["h2h_team1_win_pct_before"], errors="coerce") - 0.5
        ).abs()
        created.append("h2h_imbalance_before")
    out.attrs["symmetric_score_features"] = created
    return out


def _feature_list(df, dataset, stage, target):
    post_toss = stage == "post_toss"
    columns = feature_columns(df, post_toss, dataset)
    if stage == "pre_toss" and target == "first_innings_runs":
        # team1 is oriented to the selected first-innings batting side at fit time.
        # Keep batting/bowling history and identity; toss features remain excluded.
        columns.extend(df.attrs.get("symmetric_score_features", []))
    if target == "second_innings_runs":
        columns = list(dict.fromkeys(columns + ["first_innings_runs"]))
    columns = list(dict.fromkeys(columns))
    if target in columns:
        raise ValueError(f"Score target leaked into features: {target}")
    return columns


def score_artifact_dir(group_label, stage, target):
    """Use a separate artifact directory for every score target."""
    return SCORE_OUTPUT_ROOT / group_label / stage / target


def evaluate_score_candidate(df, dataset, group_label, target, stage, columns):
    import lightgbm as lgb
    from sklearn.metrics import mean_absolute_error

    work = df.copy()
    target_innings = 1 if target == "first_innings_runs" else 2
    work = orient_to_first_batting_team(work, target_innings=target_innings)
    work[target] = pd.to_numeric(work[target], errors="coerce")
    work = work.loc[work[target].notna() & work[target].gt(0)].copy()
    if target == "second_innings_runs":
        first = pd.to_numeric(work["first_innings_runs"], errors="coerce")
        work = work.loc[first.notna() & first.gt(0)].copy()
    if len(work) < 80:
        raise ValueError(
            f"{group_label}/{target}: only {len(work)} usable rows; "
            "minimum 80 required for a separate chronological evaluation."
        )

    train, validation, test, validation_cutoff, test_cutoff = chronological_regression_split(work)
    variants = {"full_audited": list(columns)}
    history_columns = [
        c for c in columns
        if c not in {"event_name", "source_city", "competition", "team1", "team2", "venue"}
    ]
    if history_columns and history_columns != columns:
        variants["history_without_team_venue_labels"] = history_columns

    baseline_feature = (
        "venue_first_innings_avg_backoff_strict_before"
        if target == "first_innings_runs"
        else "venue_second_innings_avg_backoff_strict_before"
    )
    validation_results = []
    for variant_name, selected in variants.items():
        if not selected:
            continue
        modes = [("direct", False)]
        if baseline_feature in train.columns and train[baseline_feature].notna().any():
            modes.append(("venue_residual", True))
        for mode_name, residual_mode in modes:
            x_train, x_validation, cat_cols = prepare_matrix(train, validation, selected)
            train_mean = float(train[target].mean())
            if residual_mode:
                baseline_train = pd.to_numeric(train[baseline_feature], errors="coerce").fillna(train_mean)
                baseline_validation = pd.to_numeric(
                    validation[baseline_feature], errors="coerce"
                ).fillna(train_mean)
                y_train = train[target].astype(float) - baseline_train
                y_validation = validation[target].astype(float) - baseline_validation
            else:
                baseline_validation = None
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
            raw_val_pred = model.predict(x_validation)
            val_pred = (
                baseline_validation.to_numpy() + raw_val_pred
                if residual_mode else raw_val_pred
            )
            val_pred = np.maximum(0.0, val_pred)
            validation_results.append({
                "variant": variant_name,
                "mode": mode_name,
                "residual_mode": residual_mode,
                "baseline_feature": baseline_feature if residual_mode else None,
                "features": selected,
                "best_iteration": int(model.best_iteration_ or 350),
                "validation_mae": float(mean_absolute_error(validation[target], val_pred)),
            })

    if not validation_results:
        raise ValueError(f"{group_label}/{target}: no eligible score feature variant.")
    selected_result = min(validation_results, key=lambda x: x["validation_mae"])
    columns = selected_result["features"]
    best_iteration = selected_result["best_iteration"]
    residual_mode = bool(selected_result["residual_mode"])

    development = pd.concat([train, validation]).sort_values(
        ["_parsed_date", "match_id"], kind="mergesort"
    )
    development_mean = float(development[target].mean())
    if residual_mode:
        baseline_development = pd.to_numeric(
            development[baseline_feature], errors="coerce"
        ).fillna(development_mean)
        y_development = development[target].astype(float) - baseline_development
    else:
        y_development = development[target].astype(float)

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
        x_development, y_development,
        sample_weight=recency_weight(development["_parsed_date"]),
        categorical_feature=development_cat_cols,
    )

    x_test = prepare_holdout_matrix(development, test, columns)
    raw_predictions = final_model.predict(x_test)
    if residual_mode:
        baseline_test = pd.to_numeric(test[baseline_feature], errors="coerce").fillna(development_mean)
        predictions = baseline_test.to_numpy() + raw_predictions
        venue_baseline_predictions = baseline_test.to_numpy()
        venue_baseline_metrics = _metrics(
            test[target], np.maximum(0.0, venue_baseline_predictions),
            np.full(len(test), development_mean, dtype=float),
        )
    else:
        predictions = raw_predictions
        venue_baseline_metrics = None
    predictions = np.maximum(0.0, predictions)
    baseline_value = development_mean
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
        "selected_feature_variant": selected_result["variant"],
        "selected_prediction_mode": selected_result["mode"],
        "residual_mode": residual_mode,
        "baseline_feature": baseline_feature if residual_mode else None,
        "baseline_fallback_value": development_mean if residual_mode else None,
        "validation_variant_metrics": [
            {k: v for k, v in item.items() if k != "features"}
            for item in validation_results
        ],
        "features": columns,
        "categorical_features": development_cat_cols,
        "holdout": _metrics(test[target], predictions, baseline),
        "venue_baseline_holdout": venue_baseline_metrics,
        "baseline_mean_runs": baseline_value,
        "evaluation_protocol": (
            "feature and direct-vs-residual mode selected on validation MAE; "
            "final refit on train+validation; chronological holdout scored once"
        ),
        "team_orientation": (
            "team1 is target-innings batting side; toss features used only in post-toss stage"
        ),
        "target_availability": (
            "first innings complete; target available at chase start"
            if target == "second_innings_runs"
            else "score target only; current match result not used as a feature"
        ),
        "prediction_contract": (
            "venue baseline + predicted residual"
            if residual_mode else "direct score prediction"
        ),
    }
    out_dir = score_artifact_dir(group_label, stage, target)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "candidate_model.pkl").open("wb") as handle:
        pickle.dump(final_model, handle)
    (out_dir / "metadata.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(
        f"{group_label}/{stage}/{target}: MAE={metrics['holdout']['mae']:.3f}; "
        f"baseline_MAE={metrics['holdout']['baseline_mae']:.3f}; "
        f"variant={selected_result['variant']}; mode={selected_result['mode']}; "
        f"validation_MAE={selected_result['validation_mae']:.3f}; "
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
        df = add_symmetric_team_features(df)
        groups = (
            df.groupby(["category", "gender"], sort=True)
            if dataset == "regular"
            else df.groupby(["gender"], sort=True)
        )
        for key, group in groups:
            # Both stages orient team1 to the target-innings batting side; only post-toss models include toss features.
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
