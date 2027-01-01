#!/usr/bin/env python3
"""Chronological calibration and validation-weighted ensemble experiment.

Each fold fits on its historical training window, uses the following validation
window for early stopping, Platt calibration, and blend-weight selection, then
scores the later disjoint test window exactly once.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.rolling_origin_validation import date_windows, cat_frames
from scripts.train_finalized_candidate import (
    REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, prepare_matrix, prepare_holdout_matrix, recency_weight,
)

OUT = Path("artifacts/candidates/calibration-ensemble/calibration_ensemble.json")


def clip(p):
    return np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)


def logits(p):
    p = clip(p)
    return np.log(p / (1 - p)).reshape(-1, 1)


def metrics(y, p):
    p = clip(p)
    return {
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }


def fit_platt(y, p):
    model = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
    model.fit(logits(p), y)
    return model


def calibrated(model, p):
    return model.predict_proba(logits(p))[:, 1]


def best_blend_weight(y, p_cb, p_lgb):
    # Select blend weight using validation only; test labels are never consulted.
    candidates = []
    for weight in np.linspace(0, 1, 21):
        blended = weight * p_cb + (1 - weight) * p_lgb
        candidates.append((float(log_loss(y, clip(blended), labels=[0, 1])), float(weight)))
    return min(candidates)[1]


def run():
    import lightgbm as lgb
    from catboost import CatBoostClassifier

    df = load_and_validate(REGULAR_PATH, "regular")
    outputs = []
    for fold, train, val, test in date_windows(df):
        for stage, post in (("pre_toss", False), ("post_toss", True)):
            cols = feature_columns(df, post)
            cats = [c for c in cols if c in CATEGORICAL_FEATURES]
            ytr = train["target_team1_won"].to_numpy()
            yv = val["target_team1_won"].to_numpy()
            yt = test["target_team1_won"].to_numpy()
            weights = recency_weight(train["_parsed_date"])

            xtr, xv, catcols = prepare_matrix(train, val, cols)
            xt = prepare_holdout_matrix(train, test, cols)
            lgbm = lgb.LGBMClassifier(
                n_estimators=350, learning_rate=.04, max_depth=6, num_leaves=31,
                subsample=.8, colsample_bytree=.8, random_state=42, n_jobs=1, verbose=-1)
            lgbm.fit(xtr, ytr, sample_weight=weights, eval_set=[(xv, yv)],
                callbacks=[lgb.early_stopping(30, verbose=False), lgb.log_evaluation(0)],
                categorical_feature=catcols)
            raw_lgb_val = lgbm.predict_proba(xv)[:, 1]
            raw_lgb_test = lgbm.predict_proba(xt)[:, 1]

            cbtr, cbv = cat_frames(train, val, cols, cats)
            _, cbt = cat_frames(train, test, cols, cats)
            cb = CatBoostClassifier(iterations=350, learning_rate=.04, depth=6,
                loss_function="Logloss", eval_metric="Logloss", random_seed=42,
                thread_count=1, verbose=False, allow_writing_files=False)
            cb.fit(cbtr, ytr, cat_features=cats, sample_weight=weights,
                eval_set=(cbv, yv), early_stopping_rounds=30, verbose=False)
            raw_cb_val = cb.predict_proba(cbv)[:, 1]
            raw_cb_test = cb.predict_proba(cbt)[:, 1]

            # Fit Platt maps on validation predictions only.
            cal_cb = fit_platt(yv, raw_cb_val)
            cal_lgb = fit_platt(yv, raw_lgb_val)
            cb_val = calibrated(cal_cb, raw_cb_val)
            lgb_val = calibrated(cal_lgb, raw_lgb_val)
            cb_test = calibrated(cal_cb, raw_cb_test)
            lgb_test = calibrated(cal_lgb, raw_lgb_test)

            weight = best_blend_weight(yv, cb_val, lgb_val)
            ensemble_test = weight * cb_test + (1 - weight) * lgb_test
            raw_weight = best_blend_weight(yv, raw_cb_val, raw_lgb_val)
            raw_ensemble_test = raw_weight * raw_cb_test + (1 - raw_weight) * raw_lgb_test

            outputs.append({
                "fold": fold, "stage": stage,
                "train_rows": len(train), "validation_rows": len(val), "test_rows": len(test),
                "test_start": str(test["_parsed_date"].min().date()),
                "test_end": str(test["_parsed_date"].max().date()),
                "best_iterations": {
                    "catboost": int(cb.get_best_iteration() + 1),
                    "lightgbm": int(lgbm.best_iteration_ or 350),
                },
                "validation_selected_weights": {
                    "calibrated_catboost_weight": weight,
                    "raw_catboost_weight": raw_weight,
                },
                "holdout": {
                    "catboost_raw": metrics(yt, raw_cb_test),
                    "lightgbm_raw": metrics(yt, raw_lgb_test),
                    "catboost_platt": metrics(yt, cb_test),
                    "lightgbm_platt": metrics(yt, lgb_test),
                    "raw_validation_weighted_ensemble": metrics(yt, raw_ensemble_test),
                    "platt_validation_weighted_ensemble": metrics(yt, ensemble_test),
                },
            })
    return {
        "purpose": "Regular dataset only. Three expanding chronological folds. Per-fold Platt calibrators and ensemble weights are fitted/selected on validation predictions; disjoint later test windows are scored once. No test labels used for calibration or blend selection. Hundred excluded from algorithm selection due small sample.",
        "calibration": "Platt sigmoid calibration via logistic regression on validation logits.",
        "ensemble": "CatBoost/LightGBM probability blend; weight grid 0.00 to 1.00 in 0.05 increments selected by validation log loss.",
        "folds": 3,
        "results": outputs,
    }


if __name__ == "__main__":
    report = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
