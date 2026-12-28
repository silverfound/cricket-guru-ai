#!/usr/bin/env python3
"""Compare saved candidate models with the current production inference on identical chronological holdouts.

The production model is loaded read-only from the main-branch checkout. Candidate artifacts
are read from a previously completed Actions artifact; this script does not train or modify models.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_finalized_candidate import (  # noqa: E402
    chronological_train_validation_test_split,
    feature_columns,
    load_and_validate,
    prepare_holdout_matrix,
)


def metrics(y_true, probabilities):
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-7, 1 - 1e-7)
    y = np.asarray(y_true, dtype=int)
    return {
        "accuracy": float(accuracy_score(y, p >= 0.5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }


def load_production_model(production_dir: Path):
    original_cwd = Path.cwd()
    os.chdir(production_dir)
    sys.path.insert(0, str(production_dir))
    try:
        model_path = production_dir / "model.py"
        spec = importlib.util.spec_from_file_location("cricket_guru_production_model", model_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Could not load production model.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if getattr(module, "_LGBM_MODEL", None) is None:
            raise RuntimeError("Production LightGBM artifact did not load; refusing heuristic fallback.")
        if getattr(module, "_FEATURE_COLS", None) is None:
            raise RuntimeError("Production feature column artifact did not load.")
        return module
    finally:
        os.chdir(original_cwd)


def production_probability(module, row, post_toss: bool) -> float:
    toss_winner = None
    toss_decision = None
    if post_toss:
        toss_winner = row.get("toss_winner")
        toss_decision = row.get("toss_decision")
        if pd.isna(toss_winner):
            toss_winner = None
        if pd.isna(toss_decision):
            toss_decision = None
    result = module.calculate_prediction(
        team1=str(row["team1"]),
        team2=str(row["team2"]),
        format_type=str(row["format"]),
        venue=str(row["venue"]),
        toss_winner=None if toss_winner is None else str(toss_winner),
        toss_decision=None if toss_decision is None else str(toss_decision),
    )
    if result.get("model_source") != "trained_lightgbm_shap":
        raise RuntimeError("Production inference fell back from trained LightGBM.")
    probs = result.get("win_probability_pct") or {}
    if row["team1"] not in probs:
        raise RuntimeError(f"Production output missing team1 probability: {row['team1']}")
    return float(probs[row["team1"]]) / 100.0


def evaluate_dataset(dataset: str, csv_path: Path, candidate_dir: Path, production):
    df = load_and_validate(csv_path, dataset)
    train, validation, test, _, test_cutoff = chronological_train_validation_test_split(df)
    development = pd.concat([train, validation], ignore_index=True)
    y = test["target_team1_won"].to_numpy(dtype=int)
    rows = []
    for stage, post_toss in (("pre_toss", False), ("post_toss", True)):
        columns = feature_columns(df, post_toss)
        x_test = prepare_holdout_matrix(development, test, columns)
        candidate_path = candidate_dir / dataset / stage / "candidate_model.pkl"
        import pickle
        with candidate_path.open("rb") as handle:
            candidate_model = pickle.load(handle)
        candidate_prob = candidate_model.predict_proba(x_test)[:, 1]
        production_prob = [
            production_probability(production, row, post_toss)
            for _, row in test.iterrows()
        ]
        candidate_scores = metrics(y, candidate_prob)
        production_scores = metrics(y, production_prob)
        baseline_p = float(development["target_team1_won"].mean())
        baseline_scores = metrics(y, np.full(len(y), baseline_p))
        rows.append({
            "dataset": dataset,
            "stage": stage,
            "test_rows": int(len(test)),
            "test_first_date": str(test["_parsed_date"].min().date()),
            "test_last_date": str(test["_parsed_date"].max().date()),
            "test_cutoff_date": str(test_cutoff.date()),
            "candidate_saved_final_model": candidate_scores,
            "current_production_inference": production_scores,
            "development_prevalence_baseline": baseline_scores,
            "candidate_minus_production": {
                key: (None if candidate_scores[key] is None or production_scores[key] is None
                      else float(candidate_scores[key] - production_scores[key]))
                for key in ("accuracy", "log_loss", "brier", "auc")
            },
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--production-dir", required=True, type=Path)
    parser.add_argument("--candidate-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    production = load_production_model(args.production_dir.resolve())
    production_commit = subprocess.check_output(
        ["git", "-C", str(args.production_dir.resolve()), "rev-parse", "HEAD"], text=True
    ).strip()
    results = []
    results += evaluate_dataset(
        "regular", ROOT / "data/model_ready/regular/match_winner_model_ready_v4.csv",
        args.candidate_dir.resolve(), production
    )
    results += evaluate_dataset(
        "hundred", ROOT / "data/model_ready/hundred/hundred_match_model_ready_v2.csv",
        args.candidate_dir.resolve(), production
    )
    report = {
        "production_main_commit": production_commit,
        "production_model_warning": (
            "This is a retrospective same-row comparison using the current main-branch "
            "production artifact and its current inference statistics. The production artifact "
            "was updated after the chronological holdout periods began, so this is descriptive, "
            "not a leakage-free historical benchmark."
        ),
        "candidate_models": "Saved final-refit candidate artifacts; no training performed by this comparison.",
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
