#!/usr/bin/env python3
"""Chronological feature-ablation diagnostics; never writes production artifacts."""
from __future__ import annotations
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score
from scripts.train_finalized_candidate import (
    REGULAR_PATH, HUNDRED_PATH, PRE_TOSS_FEATURES, POST_TOSS_FEATURES,
    CATEGORICAL_FEATURES, load_and_validate, chronological_train_validation_test_split,
    prepare_matrix, prepare_holdout_matrix, recency_weight, feature_columns,
)

OUT = Path("artifacts/candidates/feature-ablation/diagnostics.json")

def score(y, p):
    p = np.clip(np.asarray(p, dtype=float), 1e-7, 1-1e-7)
    return {
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }

def variants(cols):
    groups = {
        "full_audited": list(cols),
        "remove_event_and_city": [c for c in cols if c not in {"event_name", "source_city"}],
        "remove_event_city_competition": [c for c in cols if c not in {"event_name", "source_city", "competition"}],
        "history_without_team_venue_labels": [c for c in cols if c not in {"event_name", "source_city", "competition", "team1", "team2", "venue"}],
    }
    # Keep only meaningful, unique feature lists.
    return {k: v for k, v in groups.items() if v and len(v) == len(set(v))}

def run_dataset(label, path):
    df = load_and_validate(path, label)
    train, val, test, _, cutoff = chronological_train_validation_test_split(df)
    output = {"dataset": label, "rows": len(df), "train_rows": len(train),
              "validation_rows": len(val), "test_rows": len(test),
              "test_start": str(test["_parsed_date"].min().date()),
              "test_end": str(test["_parsed_date"].max().date()),
              "categorical_unseen": {}, "variants": []}
    base_cols = feature_columns(df, False)
    cats = [c for c in base_cols if c in CATEGORICAL_FEATURES]
    for part_name, part in (("validation", val), ("test", test)):
        output["categorical_unseen"][part_name] = {
            c: int((~part[c].astype("string").isin(train[c].dropna().astype(str))).sum())
            for c in cats if c in part.columns
        }
    for stage, post in (("pre_toss", False), ("post_toss", True)):
        cols = feature_columns(df, post)
        for variant_name, selected in variants(cols).items():
            x_train, x_val, cat_cols = prepare_matrix(train, val, selected)
            model = lgb.LGBMClassifier(
                n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
                subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1,
                verbose=-1,
            )
            model.fit(
                x_train, train["target_team1_won"],
                sample_weight=recency_weight(train["_parsed_date"]),
                eval_set=[(x_val, val["target_team1_won"])],
                callbacks=[lgb.early_stopping(30, verbose=False), lgb.log_evaluation(0)],
                categorical_feature=cat_cols,
            )
            best_iteration = int(model.best_iteration_ or 350)
            # Match production-candidate evaluation: refit on train+validation
            # using only the iteration selected on validation, then score holdout.
            development = pd.concat([train, val]).sort_values(
                ["_parsed_date", "match_id"], kind="mergesort"
            )
            x_development, _, development_cat_cols = prepare_matrix(
                development, development, selected
            )
            final_model = lgb.LGBMClassifier(
                n_estimators=max(1, best_iteration), learning_rate=0.04,
                max_depth=6, num_leaves=31, subsample=0.8,
                colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1,
            )
            final_model.fit(
                x_development, development["target_team1_won"],
                sample_weight=recency_weight(development["_parsed_date"]),
                categorical_feature=development_cat_cols,
            )
            x_test = prepare_holdout_matrix(development, test, selected)
            p = final_model.predict_proba(x_test)[:, 1]
            output["variants"].append({
                "stage": stage, "variant": variant_name, "feature_count": len(selected),
                "best_iteration": best_iteration,
                "evaluation_protocol": "validation-selected iteration; final refit on train+validation; untouched chronological test",
                "metrics": score(test["target_team1_won"], p),
                "top_features": sorted(
                    [{"feature": n, "importance": int(v)}
                     for n, v in zip(selected, final_model.feature_importances_)],
                    key=lambda x: x["importance"], reverse=True
                )[:10],
            })
    return output

def main():
    report = {
        "purpose": "Feature ablation only; same LightGBM algorithm and locked hyperparameters; chronological holdout is not used for fitting or early stopping.",
        "regular": run_dataset("regular", REGULAR_PATH),
        "hundred": run_dataset("hundred", HUNDRED_PATH),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
