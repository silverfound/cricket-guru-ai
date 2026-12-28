"""Fast, leakage-aware model bake-off for pre-match cricket winner prediction.

Research outputs are isolated under research_candidate/; production model files stay untouched.

This script benchmarks candidates on one chronological holdout. It never replaces
the production model; promotion is a separate, evidence-based step.
"""
import json
import os
import pickle
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score, log_loss, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler

from train_model import (
    DATA_DIR, MODEL_DIR, CAT_FEATURES, NUM_FEATURES,
    load_cricsheet_matches, build_features_chronological, recency_weight,
)

warnings.filterwarnings("ignore", category=UserWarning)
REPORT_PATH = os.path.join(MODEL_DIR, "model_benchmark_report.json")


def candidate_models():
    models = {
        "LightGBM": None,  # load the same library/config family as the current baseline below
        "ExtraTrees": ExtraTreesClassifier(
            n_estimators=180, min_samples_leaf=3, max_features=0.8,
            class_weight="balanced", n_jobs=-1, random_state=42,
        ),
        "RandomForest": RandomForestClassifier(
            n_estimators=180, min_samples_leaf=4, max_features=0.8,
            class_weight="balanced", n_jobs=-1, random_state=42,
        ),
        "HistGradientBoosting": HistGradientBoostingClassifier(
            max_iter=160, learning_rate=0.06, max_leaf_nodes=15,
            l2_regularization=2.0, random_state=42,
        ),
        "LogisticRegression": make_pipeline(
            StandardScaler(), LogisticRegression(C=0.3, max_iter=300, class_weight="balanced")
        ),
    }
    try:
        from xgboost import XGBClassifier
        models["XGBoost"] = XGBClassifier(
            n_estimators=180, max_depth=3, learning_rate=0.04,
            subsample=0.85, colsample_bytree=0.85, reg_lambda=3.0,
            min_child_weight=5, objective="binary:logistic", eval_metric="logloss",
            n_jobs=2, tree_method="hist", random_state=42,
        )
    except ImportError:
        print("SKIP XGBoost: package unavailable")
    try:
        from catboost import CatBoostClassifier
        models["CatBoost"] = CatBoostClassifier(
            iterations=180, depth=5, learning_rate=0.04, loss_function="Logloss",
            verbose=False, thread_count=2, random_seed=42, allow_writing_files=False,
        )
    except ImportError:
        print("SKIP CatBoost: package unavailable")
    return models


def main():
    os.makedirs(MODEL_DIR, exist_ok=True)
    matches = load_cricsheet_matches(DATA_DIR)
    if len(matches) < 100:
        raise RuntimeError(f"Not enough completed matches for a meaningful benchmark: {len(matches)}")

    features = build_features_chronological(matches)
    split = int(len(features) * 0.8)
    train, test = features.iloc[:split].copy(), features.iloc[split:].copy()
    feature_cols = CAT_FEATURES + NUM_FEATURES

    # Encode categories consistently; persist encoders with the winning candidate.
    category_encoders = {}
    for col in CAT_FEATURES:
        encoder = LabelEncoder()
        encoder.fit(train[col].astype(str))
        category_encoders[col] = encoder
        train[col] = train[col].astype(str).map(lambda x: int(encoder.transform([x])[0]) if x in encoder.classes_ else -1)
        test[col] = test[col].astype(str).map(lambda x: int(encoder.transform([x])[0]) if x in encoder.classes_ else -1)

    X_train = train[feature_cols].replace([np.inf, -np.inf], np.nan)
    X_test = test[feature_cols].replace([np.inf, -np.inf], np.nan)
    X_train = X_train.fillna(-1)
    X_test = X_test.fillna(-1)
    y_train, y_test = train["team1_won"].astype(int), test["team1_won"].astype(int)
    weights = train["date"].apply(recency_weight).to_numpy()

    models = candidate_models()
    try:
        import lightgbm as lgb
        models["LightGBM"] = lgb.LGBMClassifier(
            n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
            subsample=0.8, colsample_bytree=0.8, reg_lambda=2.0,
            random_state=42, n_jobs=2, verbosity=-1,
        )
    except ImportError:
        models.pop("LightGBM", None)

    results = []
    for name, model in models.items():
        if model is None:
            continue
        started = time.perf_counter()
        try:
            if name == "LogisticRegression":
                model.fit(X_train, y_train, logisticregression__sample_weight=weights)
            else:
                fit_args = {"sample_weight": weights}
                if name == "CatBoost":
                    fit_args["verbose"] = False
                model.fit(X_train, y_train, **fit_args)
            probabilities = np.asarray(model.predict_proba(X_test)[:, 1], dtype=float)
            probabilities = np.clip(probabilities, 1e-6, 1 - 1e-6)
            predictions = (probabilities >= 0.5).astype(int)
            elapsed = round(time.perf_counter() - started, 3)
            row = {
                "model": name,
                "train_seconds": elapsed,
                "accuracy": round(float(accuracy_score(y_test, predictions)), 5),
                "log_loss": round(float(log_loss(y_test, probabilities, labels=[0, 1])), 5),
                "brier": round(float(brier_score_loss(y_test, probabilities)), 5),
                "auc": round(float(roc_auc_score(y_test, probabilities)), 5) if y_test.nunique() == 2 else None,
                "status": "ok",
            }
            results.append(row)
            print(f'{name}: acc={row["accuracy"]:.4f} logloss={row["log_loss"]:.4f} '
                  f'brier={row["brier"]:.4f} auc={row["auc"]} train={elapsed:.2f}s')
        except Exception as exc:
            results.append({"model": name, "status": "failed", "error": str(exc)[:240]})
            print(f"{name}: FAILED ({str(exc)[:160]})")

    successful = [r for r in results if r["status"] == "ok"]
    successful.sort(key=lambda r: (r["log_loss"], r["brier"], -r["accuracy"]))
    year_counts = matches["date"].astype(str).str[:4].value_counts().sort_index()
    report = {
        "dataset_matches": int(len(matches)),
        "dataset_year_counts": {str(year): int(count) for year, count in year_counts.items()},
        "modern_priority_years": ["2024", "2025", "2026"],
        "recency_weight_policy": {"2024-2026": 5.0, "2022-2023": 2.0, "2020-2021": 1.25, "before_2020": 1.0},
        "train_matches": int(len(train)),
        "train_year_counts": {str(year): int(count) for year, count in train["date"].astype(str).str[:4].value_counts().sort_index().items()},
        "test_matches": int(len(test)),
        "test_year_counts": {str(year): int(count) for year, count in test["date"].astype(str).str[:4].value_counts().sort_index().items()},
        "test_period_start": str(test["date"].iloc[0]),
        "test_period_end": str(test["date"].iloc[-1]),
        "feature_count": len(feature_cols),
        "selection_rule": "lowest chronological holdout log_loss, then brier, then highest accuracy",
        "production_model_changed": False,
        "ranked_results": successful,
        "all_results": results,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    if not successful:
        raise RuntimeError("All candidate models failed; see benchmark output.")
    best_name = successful[0]["model"]
    with open(os.path.join(MODEL_DIR, "benchmark_winner.pkl"), "wb") as handle:
        pickle.dump(models[best_name], handle)
    with open(os.path.join(MODEL_DIR, "benchmark_encoders.pkl"), "wb") as handle:
        pickle.dump(category_encoders, handle)
    with open(os.path.join(MODEL_DIR, "benchmark_feature_cols.pkl"), "wb") as handle:
        pickle.dump(feature_cols, handle)
    report["selected_candidate_artifact"] = "research_candidate/benchmark_winner.pkl"
    report["selected_candidate_name"] = best_name
    with open(REPORT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f'BEST CANDIDATE: {successful[0]["model"]} '
          f'(logloss={successful[0]["log_loss"]}, train={successful[0]["train_seconds"]}s)')
    print(f"Report saved: {REPORT_PATH}")


if __name__ == "__main__":
    main()
