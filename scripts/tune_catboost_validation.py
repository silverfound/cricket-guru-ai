#!/usr/bin/env python3
"""Validation-selected CatBoost tuning with untouched rolling-origin test folds."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rolling_origin_validation import date_windows, cat_frames, metrics
from scripts.train_finalized_candidate import (
    REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, recency_weight,
)

OUT = Path("artifacts/candidates/catboost-tuning/catboost_tuning.json")
CONFIGS = [
    {"depth": 4, "learning_rate": 0.03, "l2_leaf_reg": 3},
    {"depth": 4, "learning_rate": 0.05, "l2_leaf_reg": 7},
    {"depth": 6, "learning_rate": 0.03, "l2_leaf_reg": 3},
    {"depth": 6, "learning_rate": 0.05, "l2_leaf_reg": 7},
    {"depth": 7, "learning_rate": 0.03, "l2_leaf_reg": 7},
    {"depth": 7, "learning_rate": 0.05, "l2_leaf_reg": 3},
]

def score(y, p):
    p = np.clip(np.asarray(p, dtype=float), 1e-7, 1-1e-7)
    return {
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }

def main():
    from catboost import CatBoostClassifier
    df = load_and_validate(REGULAR_PATH, "regular")
    outputs = []
    for fold, train, val, test in date_windows(df):
        for stage, post in (("pre_toss", False), ("post_toss", True)):
            cols = feature_columns(df, post)
            cats = [c for c in cols if c in CATEGORICAL_FEATURES]
            xtr, xv = cat_frames(train, val, cols, cats)
            _, xt = cat_frames(train, test, cols, cats)
            ytr = train["target_team1_won"].to_numpy()
            yv = val["target_team1_won"].to_numpy()
            yt = test["target_team1_won"].to_numpy()
            weights = recency_weight(train["_parsed_date"])
            trials = []
            for cfg in CONFIGS:
                model = CatBoostClassifier(
                    iterations=600, learning_rate=cfg["learning_rate"],
                    depth=cfg["depth"], l2_leaf_reg=cfg["l2_leaf_reg"],
                    loss_function="Logloss", eval_metric="Logloss",
                    random_seed=42, thread_count=1, verbose=False,
                    allow_writing_files=False,
                )
                model.fit(xtr, ytr, cat_features=cats, sample_weight=weights,
                          eval_set=(xv, yv), early_stopping_rounds=45, verbose=False)
                pv = model.predict_proba(xv)[:, 1]
                trials.append({
                    "config": cfg,
                    "best_iteration": int(model.get_best_iteration() + 1),
                    "validation": score(yv, pv),
                })
            chosen = min(trials, key=lambda x: x["validation"]["log_loss"])
            cfg = chosen["config"]
            final = CatBoostClassifier(
                iterations=chosen["best_iteration"],
                learning_rate=cfg["learning_rate"], depth=cfg["depth"],
                l2_leaf_reg=cfg["l2_leaf_reg"], loss_function="Logloss",
                eval_metric="Logloss", random_seed=42, thread_count=1,
                verbose=False, allow_writing_files=False,
            )
            # Refit on train+validation using only the validation-selected configuration.
            import pandas as pd
            dev = pd.concat([train, val]).sort_values(
                ["_parsed_date", "match_id"], kind="mergesort"
            )
            xd, _ = cat_frames(dev, dev, cols, cats)
            final.fit(xd, dev["target_team1_won"].to_numpy(),
                      cat_features=cats, sample_weight=recency_weight(dev["_parsed_date"]),
                      verbose=False)
            _, xfinal = cat_frames(dev, test, cols, cats)
            ptest = final.predict_proba(xfinal)[:, 1]
            baseline = CatBoostClassifier(
                iterations=350, learning_rate=.04, depth=6,
                loss_function="Logloss", eval_metric="Logloss",
                random_seed=42, thread_count=1, verbose=False,
                allow_writing_files=False,
            )
            baseline.fit(xtr, ytr, cat_features=cats, sample_weight=weights,
                         eval_set=(xv, yv), early_stopping_rounds=30, verbose=False)
            base_test = baseline.predict_proba(xt)[:, 1]
            outputs.append({
                "fold": fold, "stage": stage,
                "train_rows": len(train), "validation_rows": len(val),
                "test_rows": len(test),
                "test_start": str(test["_parsed_date"].min().date()),
                "test_end": str(test["_parsed_date"].max().date()),
                "validation_selected_config": cfg,
                "validation_selected_iteration": chosen["best_iteration"],
                "all_validation_trials": trials,
                "tuned_holdout": score(yt, ptest),
                "fixed_catboost_baseline_holdout": score(yt, base_test),
            })
    report = {
        "purpose": "Six modest CatBoost configurations compared using validation log-loss only in each expanding chronological fold. The selected configuration is refit on train+validation, then scored once on that fold's disjoint test window. Regular dataset only; no Hundred algorithm decision from its small sample.",
        "folds": 3, "configs_tested": CONFIGS, "results": outputs,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
