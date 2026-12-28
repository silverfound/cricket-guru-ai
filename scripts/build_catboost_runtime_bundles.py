#!/usr/bin/env python3
"""Build isolated, runtime-loadable CatBoost + Platt bundles; never touches production."""
from __future__ import annotations
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

from scripts.rolling_origin_validation import cat_frames
from scripts.train_finalized_candidate import (
    REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, recency_weight,
)
from scripts.tune_catboost_validation import CONFIGS

OUT = Path("artifacts/candidates/production-style-catboost")
EPS = 1e-6

def logits(p):
    p = np.clip(np.asarray(p, dtype=float), EPS, 1-EPS)
    return np.log(p/(1-p)).reshape(-1, 1)

def date_partition(df):
    dates = np.array(sorted(df["_parsed_date"].dt.normalize().unique()))
    a, b = int(len(dates)*.70), int(len(dates)*.85)
    if a < 2 or b <= a or b >= len(dates):
        raise ValueError("Insufficient unique dates for train/selection/calibration partitions.")
    trd, svd, cad = dates[:a], dates[a:b], dates[b:]
    parts = [df[df["_parsed_date"].dt.normalize().isin(x)].copy() for x in (trd, svd, cad)]
    train, selection, calibration = parts
    if train.empty or selection.empty or calibration.empty:
        raise ValueError("Empty chronological partition.")
    if not (train["_parsed_date"].max() < selection["_parsed_date"].min()
            and selection["_parsed_date"].max() < calibration["_parsed_date"].min()):
        raise AssertionError("Chronological partition overlap.")
    for name, part in zip(("train","selection","calibration"), parts):
        if part["target_team1_won"].nunique() != 2:
            raise ValueError(f"{name} partition lacks both target classes.")
    return train, selection, calibration

def main():
    from catboost import CatBoostClassifier
    df = load_and_validate(REGULAR_PATH, "regular")
    train, selection, calibration = date_partition(df)
    outputs = []
    for stage, post in (("pre_toss", False), ("post_toss", True)):
        cols = feature_columns(df, post)
        cats = [c for c in cols if c in CATEGORICAL_FEATURES]
        xtr, xs = cat_frames(train, selection, cols, cats)
        ytr = train["target_team1_won"].to_numpy()
        ys = selection["target_team1_won"].to_numpy()
        trials = []
        for cfg in CONFIGS:
            model = CatBoostClassifier(
                iterations=600, learning_rate=cfg["learning_rate"], depth=cfg["depth"],
                l2_leaf_reg=cfg["l2_leaf_reg"], loss_function="Logloss",
                eval_metric="Logloss", random_seed=42, thread_count=1,
                verbose=False, allow_writing_files=False,
            )
            model.fit(xtr, ytr, cat_features=cats,
                      sample_weight=recency_weight(train["_parsed_date"]),
                      eval_set=(xs, ys), early_stopping_rounds=45, verbose=False)
            pred = model.predict_proba(xs)[:, 1]
            trials.append({
                "config": cfg, "iterations": int(model.get_best_iteration()+1),
                "selection_log_loss": float(log_loss(ys, np.clip(pred, EPS, 1-EPS), labels=[0,1])),
            })
        chosen = min(trials, key=lambda x: x["selection_log_loss"])
        cfg, iterations = chosen["config"], chosen["iterations"]

        # Keep the trained model on the same earlier training window used to
        # generate the independent, later calibration predictions.
        final_model = CatBoostClassifier(
            iterations=iterations, learning_rate=cfg["learning_rate"], depth=cfg["depth"],
            l2_leaf_reg=cfg["l2_leaf_reg"], loss_function="Logloss",
            eval_metric="Logloss", random_seed=42, thread_count=1,
            verbose=False, allow_writing_files=False,
        )
        final_model.fit(xtr, ytr, cat_features=cats,
                        sample_weight=recency_weight(train["_parsed_date"]),
                        verbose=False)
        xc, _ = cat_frames(calibration, calibration, cols, cats)
        pc = final_model.predict_proba(xc)[:, 1]
        yc = calibration["target_team1_won"].to_numpy()
        calibrator = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000, random_state=42)
        calibrator.fit(logits(pc), yc)

        bundle = {
            "artifact_type": "isolated_cricket_match_winner_catboost_bundle",
            "artifact_version": 1,
            "dataset": "regular",
            "stage": stage,
            "model": final_model,
            "calibrator": calibrator,
            "feature_columns": cols,
            "categorical_features": cats,
            "categorical_missing_token": "__MISSING__",
            "target": "target_team1_won",
            "positive_class": "team1_wins",
            "selected_config": cfg,
            "selected_iterations": iterations,
            "calibration_method": "Platt sigmoid on a later, disjoint chronological calibration partition",
            "training_window": {
                "rows": len(train), "start": str(train["_parsed_date"].min().date()),
                "end": str(train["_parsed_date"].max().date()),
            },
            "selection_window": {
                "rows": len(selection), "start": str(selection["_parsed_date"].min().date()),
                "end": str(selection["_parsed_date"].max().date()),
                "log_loss": chosen["selection_log_loss"],
            },
            "calibration_window": {
                "rows": len(calibration), "start": str(calibration["_parsed_date"].min().date()),
                "end": str(calibration["_parsed_date"].max().date()),
                "raw_log_loss": float(log_loss(yc, np.clip(pc, EPS, 1-EPS), labels=[0,1])),
                "calibrated_log_loss": float(log_loss(yc, np.clip(calibrator.predict_proba(logits(pc))[:,1], EPS, 1-EPS), labels=[0,1])),
            },
            "selection_trials": trials,
            "training_note": "Research-only artifact. Training excludes selection and calibration partitions to preserve calibration/model distribution alignment. Not production-approved.",
        }
        outdir = OUT / stage
        outdir.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, outdir / "model_bundle.joblib", compress=3)
        (outdir / "metadata.json").write_text(json.dumps({k:v for k,v in bundle.items() if k not in ("model","calibrator")}, indent=2), encoding="utf-8")
        outputs.append({
            "stage": stage, "artifact": str(outdir / "model_bundle.joblib"),
            "selected_config": cfg, "iterations": iterations,
            "training_rows": len(train), "selection_rows": len(selection),
            "calibration_rows": len(calibration),
            "calibration_raw_log_loss": bundle["calibration_window"]["raw_log_loss"],
            "calibration_platt_log_loss": bundle["calibration_window"]["calibrated_log_loss"],
        })
    report = {
        "status": "research_artifacts_built",
        "production_approved": False,
        "partition_policy": "chronological 70% train / 15% config-selection / 15% independent calibration; model is not refit on calibration data",
        "artifacts": outputs,
    }
    (OUT / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
