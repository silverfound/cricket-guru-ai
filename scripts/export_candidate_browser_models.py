"""Export isolated trained LightGBM candidates to a browser-readable JSON bundle.

This is inference-only: it loads existing candidate artifacts and never trains,
rewrites, or replaces any model. The JSON contains LightGBM tree structures and
the exact feature/category schemas needed by the browser evaluator.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ARTIFACT_ROOT = ROOT / "artifacts" / "candidates"
OUTPUT = ROOT / "data" / "candidate_browser_models.json.gz"


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if hasattr(value, "item"):
        return _json_safe(value.item())
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _export_model(path: Path) -> dict:
    import joblib

    model = joblib.load(path)
    booster = getattr(model, "booster_", None)
    if booster is None:
        raise TypeError(f"{path}: expected a fitted LightGBM sklearn estimator")
    best_iteration = int(getattr(model, "best_iteration_", 0) or 0)
    dump = booster.dump_model(num_iteration=best_iteration if best_iteration > 0 else None)
    features = list(booster.feature_name())
    categories = getattr(booster, "pandas_categorical", None) or []
    metadata_path = path.parent / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
    if "checkpoint-models" in path.parts:
        from scripts.train_checkpoint_candidate import CATEGORICAL as categorical_schema
        categorical_features = [name for name in (metadata.get("features") or []) if name in categorical_schema]
    else:
        categorical_features = list(metadata.get("categorical_features") or [])
    objective = str((dump.get("objective") or "")).lower()
    return {
        "features": features,
        "categorical_features": categorical_features,
        "categorical_levels": _json_safe(categories),
        "objective": objective,
        "average_output": bool(dump.get("average_output", False)),
        "num_tree_per_iteration": int(dump.get("num_tree_per_iteration", 1)),
        "num_class": int(dump.get("num_class", 1)),
        "sigmoid": 1.0,
        "best_iteration": best_iteration if best_iteration > 0 else None,
        "tree_info": _json_safe(dump.get("tree_info", [])),
        "metadata": _json_safe(metadata),
        "source_artifact": str(path.relative_to(ROOT)),
    }


def main() -> None:
    models = {}
    for path in sorted(ARTIFACT_ROOT.rglob("*.pkl")):
        if "v1" in path.relative_to(ARTIFACT_ROOT).parts:
            continue
        if path.name not in {
            "candidate_model.pkl", "batting_team_win_probability.pkl",
            "future_runs.pkl", "future_wickets.pkl",
        }:
            continue
        rel = path.relative_to(ARTIFACT_ROOT).as_posix()
        models[rel] = _export_model(path)
    if not models:
        raise RuntimeError("No current candidate LightGBM models were exported.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".json.tmp")
    encoded = json.dumps(
        {"schema_version": 1, "engine": "lightgbm_tree_json", "models": models},
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    with gzip.open(temporary, "wb", compresslevel=9) as handle:
        handle.write(encoded)
    temporary.replace(OUTPUT)
    print(f"Exported {len(models)} trained candidate models to {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
