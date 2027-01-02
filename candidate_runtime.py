"""Runtime inference for isolated Cricket Guru AI candidate models.

This module uses the same strict-prior feature builders as candidate training.
It never falls back to the legacy production model and never guesses missing
match identity.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from scripts.train_finalized_candidate import (
    CATEGORICAL_FEATURES,
    HUNDRED_PATH,
    PRE_TOSS_FEATURES,
    POST_TOSS_FEATURES,
    REGULAR_PATH,
    TEAM_PACE_SPIN_FEATURES,
    feature_columns,
    load_and_validate,
    orient_to_first_batting_team,
    prepare_history_frame,
)
from scripts.train_checkpoint_candidate import (
    CATEGORICAL as CHECKPOINT_CATEGORICAL,
    orient_checkpoint_context,
    REGULAR_PATH as REGULAR_CHECKPOINT_PATH,
    HUNDRED_PATH as HUNDRED_CHECKPOINT_PATH,
)

ROOT = Path(__file__).resolve().parent
ARTIFACT_ROOT = ROOT / "artifacts" / "candidates"
CATEGORY_FORMAT = {
    "ODI": "ODI",
    "T20I": "T20I",
    "T20_LEAGUE": "T20",
    "THE_HUNDRED": "100BALL",
}
BALLS_PER_OVER = {"ODI": 6, "T20I": 6, "T20": 6, "100BALL": 5}
MAX_BALLS = {"ODI": 300, "T20I": 120, "T20": 120, "100BALL": 100}
CHECKPOINTS = {
    "ODI": (60, 120, 180, 210, 240, 300),
    "T20I": (36, 60, 90, 120),
    "T20": (36, 60, 90, 120),
    "100BALL": (25, 50, 75, 100),
}


def _norm(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip().casefold()


def _clean_text(value: Any, default: str = "UNMAPPED") -> str:
    if value is None or pd.isna(value):
        return default
    text = str(value).strip()
    return default if not text or text.casefold() in {"nan", "none", "null"} else text


def _dataset_label(category: str) -> str:
    return "hundred" if category == "THE_HUNDRED" else "regular"


def _group_label(category: str, gender: str) -> str:
    if category == "THE_HUNDRED":
        return f"hundred_{gender}"
    return f"regular_{category.lower()}_{gender}"


def _validate_identity(payload: dict[str, Any]) -> dict[str, Any]:
    status_text = " ".join(
        str(payload.get(key) or "") for key in ("status", "state", "description")
    ).casefold().replace("-", " ")
    unsupported_markers = (
        "dls", "duckworth lewis", "super over", "revised target", "revised overs", "rain",
    )
    if any(marker in status_text for marker in unsupported_markers):
        raise ValueError("DLS/revised-target, rain-affected and Super Over matches are not supported.")

    category = _clean_text(payload.get("category"), "").upper()
    gender = _clean_text(payload.get("gender"), "").lower()
    format_type = _clean_text(payload.get("format_type"), "").upper()
    team1 = _clean_text(payload.get("team1"), "")
    team2 = _clean_text(payload.get("team2"), "")
    venue = _clean_text(payload.get("venue"), "")
    match_date = pd.to_datetime(payload.get("match_date"), errors="coerce")

    if category not in CATEGORY_FORMAT:
        raise ValueError("Unsupported or missing match category; no format fallback is allowed.")
    if format_type != CATEGORY_FORMAT[category]:
        raise ValueError(f"{category} requires training format {CATEGORY_FORMAT[category]}.")
    if gender not in {"male", "female"}:
        raise ValueError("Gender must be explicitly supplied as male or female.")
    if not team1 or not team2 or _norm(team1) == _norm(team2):
        raise ValueError("Two distinct, explicit team names are required.")
    if not venue:
        raise ValueError("An explicit ground/venue is required.")
    if pd.isna(match_date):
        raise ValueError("A valid match_date is required for strict-prior history.")
    if match_date.tzinfo is not None:
        match_date = match_date.tz_convert(None)
    return {
        **payload,
        "category": category,
        "gender": gender,
        "format_type": format_type,
        "team1": team1,
        "team2": team2,
        "venue": venue,
        "match_date": match_date.normalize(),
        "competition": _clean_text(payload.get("competition")),
        "event_name": _clean_text(payload.get("event_name")),
        "source_city": _clean_text(payload.get("source_city"), ""),
    }


@lru_cache(maxsize=2)
def _raw_history(label: str) -> pd.DataFrame:
    path = ROOT / (HUNDRED_PATH if label == "hundred" else REGULAR_PATH)
    if not path.is_file():
        raise FileNotFoundError(f"Candidate history dataset is missing: {path}")
    return pd.read_csv(path)


@lru_cache(maxsize=2)
def _processed_history(label: str) -> pd.DataFrame:
    path = ROOT / (HUNDRED_PATH if label == "hundred" else REGULAR_PATH)
    return load_and_validate(path, label)


@lru_cache(maxsize=128)
def _load_model(model_path: str, metadata_path: str):
    model = joblib.load(model_path)
    with open(metadata_path, "r", encoding="utf-8") as handle:
        metadata = json.load(handle)
    return model, metadata


def _set_if_present(row: pd.Series, key: str, value: Any) -> None:
    if key in row.index:
        row[key] = value


def _resolve_historical_venue(raw: pd.DataFrame, requested: str, source_city: str = "") -> str:
    """Resolve only unambiguous ground aliases already present in training history."""
    requested = str(requested or "").strip()
    if not requested or "venue" not in raw.columns:
        return requested
    venues = raw["venue"].fillna("").astype(str).str.strip()
    normalized = venues.str.casefold()
    exact = normalized.eq(requested.casefold())
    if exact.any():
        return venues.loc[exact].iloc[-1]

    base = requested.split(",", 1)[0].strip()
    if not base:
        return requested
    base_mask = venues.map(lambda value: value.split(",", 1)[0].strip().casefold() == base.casefold())
    matches = raw.loc[base_mask].copy()
    if matches.empty:
        return requested

    city = str(source_city or "").strip().casefold()
    if city and "source_city" in matches.columns:
        city_mask = matches["source_city"].fillna("").astype(str).str.strip().str.casefold().eq(city)
        city_matches = matches.loc[city_mask]
        unique_city_venues = city_matches["venue"].dropna().astype(str).str.strip().unique()
        if len(unique_city_venues) == 1:
            return unique_city_venues[0]
        known_cities = matches["source_city"].dropna().astype(str).str.strip().str.casefold().unique()
        if len(known_cities) > 1:
            return requested

    unique_venues = matches["venue"].dropna().astype(str).str.strip().unique()
    return unique_venues[0] if len(unique_venues) == 1 else requested


def _make_synthetic_row(payload: dict[str, Any], raw: pd.DataFrame) -> pd.Series:
    row = raw.iloc[-1].copy()
    # Do not carry a previous match's form, toss, venue, or player features into
    # a new fixture. Strict-prior builders below will rebuild the usable fields.
    for column in row.index:
        if str(column).endswith("_before"):
            row[column] = np.nan
    for column in POST_TOSS_FEATURES:
        _set_if_present(row, column, np.nan)
    for column in TEAM_PACE_SPIN_FEATURES:
        _set_if_present(row, column, np.nan)

    category = payload["category"]
    fmt = payload["format_type"]
    team1, team2 = payload["team1"], payload["team2"]
    toss_winner = str(payload.get("toss_winner") or "").strip()
    toss_decision = str(payload.get("toss_decision") or "").strip().lower()
    if toss_decision in {"field", "bowl", "chase"}:
        toss_decision = "bowl"
    elif toss_decision == "bat":
        toss_decision = "bat"
    elif toss_decision:
        raise ValueError("Toss decision must be bat or bowl/field.")
    if toss_winner and _norm(toss_winner) not in {_norm(team1), _norm(team2)}:
        raise ValueError("Toss winner must be one of the two supplied teams.")
    if bool(toss_winner) != bool(toss_decision):
        raise ValueError("Toss winner and toss decision must be supplied together.")

    first_batting = str(payload.get("first_innings_batting_team") or "").strip()
    if toss_winner and not first_batting:
        first_batting = toss_winner if toss_decision == "bat" else (
            team2 if _norm(toss_winner) == _norm(team1) else team1
        )
    if first_batting and _norm(first_batting) not in {_norm(team1), _norm(team2)}:
        raise ValueError("First-innings batting team must be team1 or team2.")
    if toss_winner and first_batting:
        expected = toss_winner if toss_decision == "bat" else (
            team2 if _norm(toss_winner) == _norm(team1) else team1
        )
        if _norm(first_batting) != _norm(expected):
            raise ValueError("First-innings batting team conflicts with the supplied toss.")

    balls_per_over = BALLS_PER_OVER[fmt]
    max_balls = MAX_BALLS[fmt]
    second_batting = (
        team2 if _norm(first_batting) == _norm(team1) else team1
    ) if first_batting else team2
    source_match_type = "T20" if category in {"T20_LEAGUE", "THE_HUNDRED"} else fmt
    city = str(payload.get("source_city") or "").strip()
    venue = _resolve_historical_venue(raw, payload["venue"], city)
    if not city and "," in venue:
        city = venue.rsplit(",", 1)[-1].strip()

    values = {
        "match_id": -1,
        "date": payload["match_date"].strftime("%Y-%m-%d"),
        "team1": team1,
        "team2": team2,
        "winner": team1,  # synthetic label; same-day grouping prevents it leaking
        "format": fmt,
        "gender": payload["gender"],
        "category": category,
        "venue": venue,
        "venue_key": _norm(venue),
        "competition": payload["competition"],
        "event_name": payload["event_name"],
        "source_venue": venue,
        "source_city": city or np.nan,
        "source_gender": payload["gender"],
        "source_match_type": source_match_type,
        "history_scope_gender": payload["gender"],
        "history_scope_category": category,
        "balls_per_over": balls_per_over,
        "first_innings_runs": 150.0,
        "second_innings_runs": 145.0,
        "first_innings_wickets": 5.0,
        "second_innings_wickets": 7.0,
        "first_innings_balls": float(max_balls),
        "second_innings_balls": float(max_balls),
        "first_innings_run_rate": 150.0 / (max_balls / balls_per_over),
        "second_innings_run_rate": 145.0 / (max_balls / balls_per_over),
        "team1_batted_first": (
            float(_norm(first_batting) == _norm(team1)) if first_batting else np.nan
        ),
        "toss_winner": toss_winner or np.nan,
        "toss_decision": toss_decision or np.nan,
        "toss_decision_raw": toss_decision or np.nan,
        "toss_win_team1": (
            float(_norm(toss_winner) == _norm(team1)) if toss_winner else np.nan
        ),
        "toss_winner_batted_first": (
            float(toss_decision == "bat") if toss_winner else np.nan
        ),
        "toss_bat_team1": (
            float(_norm(toss_winner) == _norm(team1) and toss_decision == "bat")
            if toss_winner else np.nan
        ),
        "batting_first_team": first_batting or team1,
        "batting_second_team": second_batting,
        "batting_team": first_batting or team1,
        "bowling_team": second_batting,
        "outcome_method": "normal",
        "result_type": "completed",
        "outcome_by_runs": np.nan,
        "outcome_by_wickets": np.nan,
        "target_team1_won": 1,
    }
    for key, value in values.items():
        _set_if_present(row, key, value)
    return row


def _apply_pace_spin_features(
    row: pd.Series, history: pd.DataFrame, payload: dict[str, Any]
) -> pd.Series:
    match_date = payload["match_date"]
    fmt = payload["format_type"]
    gender = payload["gender"]
    scoped = history.loc[
        history["format"].astype(str).eq(fmt)
        & history["gender"].astype(str).str.lower().eq(gender)
        & history["_parsed_date"].lt(match_date)
    ]
    for current_side, team in (("team1", payload["team1"]), ("team2", payload["team2"])):
        team_rows = scoped.loc[
            scoped["team1"].astype(str).map(_norm).eq(_norm(team))
            | scoped["team2"].astype(str).map(_norm).eq(_norm(team))
        ]
        if team_rows.empty:
            for feature in TEAM_PACE_SPIN_FEATURES:
                if feature.startswith("team1_"):
                    _set_if_present(row, current_side + feature[len("team1"):], np.nan)
            continue
        last = team_rows.sort_values(
            ["_parsed_date", "match_id"], kind="mergesort"
        ).iloc[-1]
        history_side = "team1" if _norm(last["team1"]) == _norm(team) else "team2"
        for feature in TEAM_PACE_SPIN_FEATURES:
            if not feature.startswith("team1_"):
                continue
            suffix = feature[len("team1"):]
            source = history_side + suffix
            target = current_side + suffix
            _set_if_present(row, target, last.get(source, np.nan))
    return row


@lru_cache(maxsize=512)
def _feature_row_cached(
    category: str,
    gender: str,
    format_type: str,
    team1: str,
    team2: str,
    venue: str,
    competition: str,
    event_name: str,
    match_date_iso: str,
    toss_winner: str,
    toss_decision: str,
    first_batting: str,
    source_city: str,
) -> dict[str, Any]:
    label = _dataset_label(category)
    raw = _raw_history(label).copy()
    payload = {
        "category": category,
        "gender": gender,
        "format_type": format_type,
        "team1": team1,
        "team2": team2,
        "venue": venue,
        "competition": competition,
        "event_name": event_name,
        "match_date": pd.Timestamp(match_date_iso),
        "toss_winner": toss_winner or None,
        "toss_decision": toss_decision or None,
        "first_innings_batting_team": first_batting or None,
        "source_city": source_city or None,
    }
    synthetic = _make_synthetic_row(payload, raw)
    combined = pd.concat([raw, pd.DataFrame([synthetic])], ignore_index=True)
    prepared = prepare_history_frame(combined, label, include_pace_spin=False)
    match_row = prepared.loc[prepared["match_id"].astype(str).eq("-1")]
    if match_row.empty:
        raise ValueError("Synthetic prediction row was excluded by match validation.")
    row = match_row.iloc[-1].copy()
    row = _apply_pace_spin_features(row, _processed_history(label), payload)
    return row.to_dict()


def build_prediction_row(payload: dict[str, Any]) -> pd.Series:
    p = _validate_identity(payload)
    toss_winner = str(p.get("toss_winner") or "").strip()
    toss_decision = str(p.get("toss_decision") or "").strip().lower()
    if toss_decision in {"field", "bowl", "chase"}:
        toss_decision = "bowl"
    first_batting = str(p.get("first_innings_batting_team") or "").strip()
    if toss_winner and not first_batting:
        first_batting = toss_winner if toss_decision == "bat" else (
            p["team2"] if _norm(toss_winner) == _norm(p["team1"]) else p["team1"]
        )
    key = (
        p["category"], p["gender"], p["format_type"], p["team1"], p["team2"],
        p["venue"], p["competition"], p["event_name"],
        p["match_date"].strftime("%Y-%m-%d"), toss_winner, toss_decision,
        first_batting, str(p.get("source_city") or ""),
    )
    return pd.Series(_feature_row_cached(*key))


def _model_input(
    model, metadata: dict[str, Any], row: dict[str, Any],
    categorical_override: list[str] | None = None,
) -> pd.DataFrame:
    features = list(metadata.get("features") or model.booster_.feature_name())
    categorical = list(
        categorical_override
        if categorical_override is not None
        else metadata.get("categorical_features") or []
    )
    category_levels = getattr(model.booster_, "pandas_categorical", None) or []
    if categorical and len(category_levels) != len(categorical):
        raise ValueError(
            "Candidate categorical schema does not match the saved LightGBM model."
        )
    frame = pd.DataFrame([{name: row.get(name, np.nan) for name in features}])
    for index, name in enumerate(categorical):
        value = frame.at[0, name]
        levels = category_levels[index]
        frame[name] = pd.Categorical([value], categories=levels)
    for name in features:
        if name not in categorical:
            frame[name] = pd.to_numeric(frame[name], errors="coerce")
    return frame[features]


def _winner_prediction(row: pd.Series, category: str, gender: str, stage: str) -> dict[str, Any]:
    group = _group_label(category, gender)
    folder = ARTIFACT_ROOT / "finalized-lightgbm" / "exact-best-iteration" / group / stage
    model_path, metadata_path = folder / "candidate_model.pkl", folder / "metadata.json"
    if not model_path.is_file() or not metadata_path.is_file():
        return {"available": False, "reason": f"No {stage} candidate for {group}."}
    model, metadata = _load_model(str(model_path), str(metadata_path))
    x = _model_input(model, metadata, row.to_dict())
    raw_probability = float(model.predict_proba(x)[0, 1])
    elo_diff = pd.to_numeric(pd.Series([row.get("elo_diff_before")]), errors="coerce").iloc[0]
    if pd.isna(elo_diff):
        elo_diff = 0.0
    elo_probability = 1.0 / (1.0 + 10.0 ** (-float(elo_diff) / 400.0))
    model_weight = float(metadata.get("elo_blend_model_weight", 1.0))
    probability = model_weight * raw_probability + (1.0 - model_weight) * elo_probability
    elo_holdout = metadata.get("elo_baseline_holdout") or {}
    holdout = {
        "accuracy": metadata.get("accuracy"),
        "log_loss": metadata.get("log_loss"),
        "brier": metadata.get("brier"),
        "auc": metadata.get("auc"),
        "baseline_log_loss": metadata.get("baseline_log_loss"),
        "elo_baseline_log_loss": elo_holdout.get("log_loss"),
        "test_rows": metadata.get("test_rows"),
    }
    auc = holdout["auc"]
    log_loss = holdout["log_loss"]
    reference_losses = [
        float(value) for value in (holdout["baseline_log_loss"], holdout["elo_baseline_log_loss"])
        if value is not None and np.isfinite(float(value))
    ]
    reference_log_loss = min(reference_losses) if reference_losses else None
    holdout["strongest_reference_log_loss"] = reference_log_loss
    reliable = (
        auc is not None and log_loss is not None and reference_log_loss is not None
        and float(auc) >= 0.55 and float(log_loss) <= reference_log_loss + 1e-9
    )
    elo_team1_rating = pd.to_numeric(pd.Series([row.get("team1_strength_before")]), errors="coerce").iloc[0]
    elo_team2_rating = pd.to_numeric(pd.Series([row.get("team2_strength_before")]), errors="coerce").iloc[0]
    confidence = (
        "high" if reliable and float(auc) >= 0.75
        else "moderate" if reliable and float(auc) >= 0.62
        else "low"
    )
    return {
        "available": bool(reliable),
        "reason": None if reliable else "Candidate did not beat the stronger chronological reference (Elo or prior baseline).",
        "stage": stage,
        "team1": row["team1"],
        "team2": row["team2"],
        "team1_win_probability_pct": round(probability * 100.0, 1) if reliable else None,
        "team2_win_probability_pct": round((1.0 - probability) * 100.0, 1) if reliable else None,
        "raw_model_team1_probability_pct": round(raw_probability * 100.0, 1) if reliable else None,
        "elo_team1_probability_pct": round(elo_probability * 100.0, 1),
        "elo_team1_rating": None if pd.isna(elo_team1_rating) else round(float(elo_team1_rating), 1),
        "elo_team2_rating": None if pd.isna(elo_team2_rating) else round(float(elo_team2_rating), 1),
        "elo_model_weight": model_weight,
        "confidence": confidence,
        "holdout": holdout,
        "selected_feature_variant": metadata.get("selected_feature_variant"),
    }


def _score_prediction(
    row: pd.Series, category: str, gender: str, stage: str,
    batting_team: str, target: str = "first_innings_runs", target_innings: int = 1,
) -> dict[str, Any]:
    group = _group_label(category, gender)
    folder = ARTIFACT_ROOT / "score-forecast" / group / stage / target
    model_path, metadata_path = folder / "candidate_model.pkl", folder / "metadata.json"
    if not model_path.is_file() or not metadata_path.is_file():
        return {"available": False, "reason": f"No score candidate for {group}/{stage}/{target}."}
    oriented = orient_to_first_batting_team(
        pd.DataFrame([row.to_dict()]), target_innings=target_innings
    ).iloc[0]
    model, metadata = _load_model(str(model_path), str(metadata_path))
    x = _model_input(model, metadata, oriented.to_dict())
    prediction = float(model.predict(x)[0])
    residual_mode = bool(metadata.get("residual_mode"))
    baseline_feature = metadata.get("baseline_feature")
    baseline = (
        pd.to_numeric(pd.Series([oriented.get(baseline_feature)]), errors="coerce").iloc[0]
        if baseline_feature else np.nan
    )
    if residual_mode:
        if pd.isna(baseline):
            baseline = float(metadata.get("baseline_fallback_value") or 0.0)
        prediction += float(baseline)
    prediction = max(0.0, prediction)
    holdout = metadata.get("holdout") or {}
    mae = holdout.get("mae")
    mean_baseline_mae = holdout.get("baseline_mae")
    venue_holdout = metadata.get("venue_baseline_holdout") or {}
    venue_baseline_mae = venue_holdout.get("mae")
    available_baselines = [
        float(value) for value in (mean_baseline_mae, venue_baseline_mae)
        if value is not None and np.isfinite(float(value)) and float(value) > 0
    ]
    reference_baseline_mae = min(available_baselines) if available_baselines else None
    improvement = (
        (float(reference_baseline_mae) - float(mae)) / float(reference_baseline_mae)
        if mae is not None and reference_baseline_mae is not None else None
    )
    reliable = improvement is not None and improvement >= 0.03
    confidence = (
        "high" if reliable and improvement >= 0.10
        else "moderate" if reliable
        else "low"
    )
    return {
        "available": bool(reliable),
        "reason": None if reliable else "Score candidate did not beat the strongest available chronological mean/venue baseline by at least 3%.",
        "batting_team": batting_team,
        "projected_total": round(prediction) if reliable else None,
        "prediction_mode": metadata.get("selected_prediction_mode"),
        "residual_mode": residual_mode,
        "confidence": confidence,
        "holdout_mae": mae,
        "baseline_mae": reference_baseline_mae,
        "mean_baseline_mae": mean_baseline_mae,
        "venue_baseline_mae": venue_baseline_mae,
        "holdout_improvement_pct": round(improvement * 100.0, 1) if improvement is not None else None,
    }



@lru_cache(maxsize=2)
def _browser_checkpoint_history(label: str) -> pd.DataFrame:
    path = ROOT / (HUNDRED_CHECKPOINT_PATH if label == "hundred" else REGULAR_CHECKPOINT_PATH)
    if not path.is_file():
        return pd.DataFrame()
    return pd.read_csv(path)


def _browser_checkpoint_progression(payload: dict[str, Any]) -> dict[str, Any]:
    label = _dataset_label(payload["category"])
    history = _browser_checkpoint_history(label)
    required = {"format", "gender", "venue", "innings", "checkpoint_balls", "score", "innings_final_score", "date"}
    if history.empty or not required.issubset(history.columns):
        return {}
    dates = pd.to_datetime(history["date"], errors="coerce")
    scoped = history.loc[
        history["format"].astype(str).str.upper().eq(payload["category"])
        & history["gender"].astype(str).str.lower().eq(payload["gender"])
        & pd.to_numeric(history["innings"], errors="coerce").eq(1)
        & dates.lt(payload["match_date"])
    ].copy()
    scoped["_date"] = dates.loc[scoped.index]
    scoped["score"] = pd.to_numeric(scoped["score"], errors="coerce")
    scoped["final"] = pd.to_numeric(scoped["innings_final_score"], errors="coerce")
    scoped = scoped.loc[scoped["final"].gt(0) & scoped["score"].ge(0)]
    venue = _norm(payload["venue"])
    venue_rows = scoped.loc[scoped["venue"].astype(str).map(_norm).eq(venue)]
    checkpoints = CHECKPOINTS[payload["format_type"]]
    result = {}
    for balls in checkpoints:
        selected = venue_rows.loc[pd.to_numeric(venue_rows["checkpoint_balls"], errors="coerce").eq(balls)]
        source = "venue"
        if len(selected) < 6:
            selected = scoped.loc[pd.to_numeric(scoped["checkpoint_balls"], errors="coerce").eq(balls)]
            source = "format_gender"
        ratios = (selected["score"] / selected["final"]).replace([np.inf, -np.inf], np.nan).dropna()
        if len(ratios) >= 6:
            result[str(balls)] = {
                "fraction": float(np.clip(ratios.median(), 0.05, 0.98)),
                "sample_count": int(len(ratios)),
                "source": source,
            }
    if "180" in result and "240" in result:
        result["210"] = {
            "fraction": (result["180"]["fraction"] + result["240"]["fraction"]) / 2.0,
            "sample_count": min(result["180"]["sample_count"], result["240"]["sample_count"]),
            "source": "interpolated_30_to_40_overs",
        }
    return result


def _browser_chase_checkpoint_profile(payload: dict[str, Any]) -> dict[str, Any]:
    label = _dataset_label(payload["category"])
    history = _browser_checkpoint_history(label)
    required = {"format", "gender", "venue", "innings", "checkpoint_balls", "score", "wickets", "date"}
    if history.empty or not required.issubset(history.columns):
        return {}
    dates = pd.to_datetime(history["date"], errors="coerce")
    scoped = history.loc[
        history["format"].astype(str).str.upper().eq(payload["category"])
        & history["gender"].astype(str).str.lower().eq(payload["gender"])
        & pd.to_numeric(history["innings"], errors="coerce").eq(2)
        & dates.lt(payload["match_date"])
    ].copy()
    scoped["score"] = pd.to_numeric(scoped["score"], errors="coerce")
    scoped["wickets"] = pd.to_numeric(scoped["wickets"], errors="coerce")
    scoped = scoped.loc[scoped["score"].ge(0) & scoped["wickets"].between(0, 10)]
    venue = _norm(payload["venue"])
    venue_rows = scoped.loc[scoped["venue"].astype(str).map(_norm).eq(venue)]
    result = {}
    for balls in CHECKPOINTS[payload["format_type"]]:
        selected = venue_rows.loc[pd.to_numeric(venue_rows["checkpoint_balls"], errors="coerce").eq(balls)]
        source = "venue"
        if len(selected) < 6:
            selected = scoped.loc[pd.to_numeric(scoped["checkpoint_balls"], errors="coerce").eq(balls)]
            source = "format_gender"
        if len(selected) >= 6:
            result[str(balls)] = {
                "median_score": float(selected["score"].median()),
                "median_wickets": float(selected["wickets"].median()),
                "sample_count": int(len(selected)),
                "source": source,
            }
    return result


def _browser_json_clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _browser_json_clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_browser_json_clean(item) for item in value]
    if value is None:
        return None
    if isinstance(value, (np.integer, np.floating, np.bool_)):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if pd.isna(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def build_browser_feature_context(payload: dict[str, Any]) -> dict[str, Any]:
    """Build inference-ready feature rows for client-side use of the same trained models.

    Historical features are computed here by the existing strict-prior pipeline.
    The browser receives only the resulting match/context rows, never raw history.
    """
    p = _validate_identity(payload)
    label = _dataset_label(p["category"])
    raw = _raw_history(label)
    pre_row = build_prediction_row({**p, "toss_winner": None, "toss_decision": None,
                                    "first_innings_batting_team": None})
    scenarios: dict[str, Any] = {}
    teams = [p["team1"], p["team2"]]
    for toss_winner in teams:
        for decision in ("bat", "bowl"):
            first = toss_winner if decision == "bat" else (
                teams[1] if _norm(toss_winner) == _norm(teams[0]) else teams[0]
            )
            row = pre_row.copy()
            team1_wins_toss = _norm(toss_winner) == _norm(teams[0])
            team1_bats_first = _norm(first) == _norm(teams[0])
            row["toss_win_team1"] = float(team1_wins_toss)
            row["toss_decision"] = decision
            row["team1_batted_first"] = float(team1_bats_first)
            row["toss_winner_batted_first"] = float(decision == "bat")
            row["toss_bat_team1"] = float(team1_wins_toss and decision == "bat")
            match_frame = pd.DataFrame([row.to_dict()])
            selected = feature_columns(match_frame, post_toss=True, dataset=label)
            oriented_rows = {}
            for innings, batting in ((1, first), (2, teams[1] if _norm(first) == _norm(teams[0]) else teams[0])):
                bowling = teams[1] if _norm(batting) == _norm(teams[0]) else teams[0]
                states = pd.DataFrame([{
                    "match_id": -1, "innings": innings,
                    "batting_team": batting, "bowling_team": bowling,
                    "checkpoint_balls": 1, "score": 0, "wickets": 0,
                    "balls_remaining": MAX_BALLS[p["format_type"]] - 1,
                    "run_rate": 0.0, "target": np.nan, "runs_to_target": np.nan,
                }])
                enriched, _, _, _ = orient_checkpoint_context(
                    states, match_frame, selected, CHECKPOINT_CATEGORICAL
                )
                oriented_rows[str(innings)] = enriched.iloc[0].to_dict()
            scenarios[f"{_norm(toss_winner)}|{decision}"] = {
                "match_row": row.to_dict(),
                "checkpoint_context": oriented_rows,
                "first_innings_batting_team": first,
            }
    return {
        "schema_version": 1,
        "team1": p["team1"],
        "team2": p["team2"],
        "category": p["category"],
        "gender": p["gender"],
        "format_type": p["format_type"],
        "pre_toss_row": _browser_json_clean(pre_row.to_dict()),
        "checkpoint_progression": _browser_json_clean(_browser_checkpoint_progression(p)),
        "chase_checkpoint_profile": _browser_json_clean(_browser_chase_checkpoint_profile(p)),
        "scenarios": _browser_json_clean(scenarios),
    }

def predict_match(payload: dict[str, Any]) -> dict[str, Any]:
    p = _validate_identity(payload)
    row = build_prediction_row(p)
    category, gender = p["category"], p["gender"]
    toss_present = bool(p.get("toss_winner") and p.get("toss_decision"))
    first_batting = str(p.get("first_innings_batting_team") or "").strip()
    if toss_present and not first_batting:
        first_batting = str(row.get("batting_first_team") or "")
    result: dict[str, Any] = {
        "status": "ok",
        "match_identity": {
            "team1": p["team1"], "team2": p["team2"], "category": category,
            "format": p["format_type"], "gender": gender, "venue": p["venue"],
            "competition": p["competition"], "match_date": p["match_date"].strftime("%Y-%m-%d"),
        },
        "winner_pre_toss": _winner_prediction(row, category, gender, "pre_toss"),
    }
    if toss_present:
        result["winner_post_toss"] = _winner_prediction(row, category, gender, "post_toss")
    if first_batting:
        score_stage = "post_toss" if toss_present else "pre_toss"
        result["first_innings_score"] = _score_prediction(
            row, category, gender, score_stage, first_batting,
            target="first_innings_runs", target_innings=1,
        )
    else:
        result["first_innings_score"] = {
            "available": False,
            "reason": "Select the first-innings batting team to forecast its score.",
        }
    return result


def predict_checkpoint(payload: dict[str, Any]) -> dict[str, Any]:
    p = _validate_identity(payload)
    row = build_prediction_row(p)
    category, gender, fmt = p["category"], p["gender"], p["format_type"]
    innings = int(payload.get("innings") or 0)
    if innings not in {1, 2}:
        raise ValueError("innings must be 1 or 2.")
    first_batting = str(payload.get("first_innings_batting_team") or "").strip()
    if not first_batting:
        raise ValueError("First-innings batting team is required for checkpoint context.")
    batting_team = str(payload.get("batting_team") or "").strip()
    bowling_team = str(payload.get("bowling_team") or "").strip()
    if _norm(batting_team) not in {_norm(p["team1"]), _norm(p["team2"])}:
        raise ValueError("batting_team must match one of the two teams.")
    if _norm(bowling_team) not in {_norm(p["team1"]), _norm(p["team2"])}:
        raise ValueError("bowling_team must match one of the two teams.")
    if _norm(batting_team) == _norm(bowling_team):
        raise ValueError("batting_team and bowling_team must be different.")
    expected_batting = first_batting if innings == 1 else (
        p["team2"] if _norm(first_batting) == _norm(p["team1"]) else p["team1"]
    )
    if _norm(batting_team) != _norm(expected_batting):
        raise ValueError("Batting team does not match the selected innings.")
    checkpoint_balls = int(payload.get("checkpoint_balls") or 0)
    if not 1 <= checkpoint_balls <= MAX_BALLS[fmt]:
        raise ValueError(
            f"checkpoint_balls must be between 1 and {MAX_BALLS[fmt]} legal balls for {fmt}."
        )
    score = int(payload.get("score") or 0)
    wickets = int(payload.get("wickets") or 0)
    if score < 0 or not 0 <= wickets <= 10:
        raise ValueError("score must be non-negative and wickets must be between 0 and 10.")
    target = payload.get("target")
    if innings == 2:
        if target is None or int(target) <= 0:
            raise ValueError("A positive target is required for the second innings.")
        target = int(target)
    else:
        target = np.nan

    max_balls = MAX_BALLS[fmt]
    bpo = BALLS_PER_OVER[fmt]
    balls_remaining = max(0, max_balls - checkpoint_balls)
    overs_bowled = checkpoint_balls / bpo
    state = {
        "match_id": -1,
        "innings": innings,
        "batting_team": batting_team,
        "bowling_team": bowling_team,
        "checkpoint_balls": checkpoint_balls,
        "score": score,
        "wickets": wickets,
        "balls_remaining": balls_remaining,
        "run_rate": score / overs_bowled if overs_bowled else 0.0,
        "target": target,
        "runs_to_target": max(0, target - score) if innings == 2 else np.nan,
    }
    states = pd.DataFrame([state])
    matches = pd.DataFrame([row.to_dict()])
    label = _dataset_label(category)
    selected = feature_columns(matches, post_toss=True, dataset=label)
    enriched, _, _, _ = orient_checkpoint_context(
        states, matches, selected, CATEGORICAL_FEATURES
    )
    group = (
        f"hundred_{gender}_{innings}" if category == "THE_HUNDRED"
        else f"regular_{category.lower()}_{gender}_{innings}"
    )
    folder = ARTIFACT_ROOT / "checkpoint-models" / group
    metadata_path = folder / "metadata.json"
    if not metadata_path.is_file():
        return {"available": False, "reason": f"No checkpoint model for {group}."}
    with open(metadata_path, "r", encoding="utf-8") as handle:
        metadata = json.load(handle)
    features = list(metadata["features"])
    categorical = [name for name in features if name in CHECKPOINT_CATEGORICAL]

    outputs = {}
    for target_name, filename in (
        ("batting_team_win_probability", "batting_team_win_probability.pkl"),
        ("future_runs", "future_runs.pkl"),
        ("future_wickets", "future_wickets.pkl"),
    ):
        model_path = folder / filename
        if not model_path.is_file():
            outputs[target_name] = None
            continue
        model, _ = _load_model(str(model_path), str(metadata_path))
        x = _model_input(
            model, {"features": features}, enriched.iloc[0].to_dict(),
            categorical_override=categorical,
        )
        outputs[target_name] = (
            float(model.predict_proba(x)[0, 1])
            if target_name == "batting_team_win_probability"
            else float(model.predict(x)[0])
        )

    future_runs = max(0.0, outputs.get("future_runs") or 0.0)
    future_wickets = max(0.0, min(float(10 - wickets), outputs.get("future_wickets") or 0.0))
    win_probability = outputs.get("batting_team_win_probability")
    model_reports = metadata.get("models") or {}
    win_holdout = (model_reports.get("batting_team_win_probability") or {}).get("holdout") or {}
    run_holdout = (model_reports.get("future_runs") or {}).get("holdout") or {}
    wicket_holdout = (model_reports.get("future_wickets") or {}).get("holdout") or {}
    auc = win_holdout.get("auc")
    accuracy = win_holdout.get("accuracy")
    win_reliable = (
        win_probability is not None and auc is not None and accuracy is not None
        and float(auc) >= 0.60 and float(accuracy) >= 0.55
    )
    confidence = "high" if win_reliable and float(auc) >= 0.75 else (
        "moderate" if win_reliable and float(auc) >= 0.62 else "low"
    )
    return {
        "available": any(value is not None for value in outputs.values()),
        "win_probability_available": bool(win_reliable),
        "reason": None if win_reliable else "Checkpoint win-probability model did not meet the chronological holdout reliability gate.",
        "innings": innings,
        "checkpoint_balls": checkpoint_balls,
        "checkpoint_overs": checkpoint_balls / bpo,
        "batting_team": batting_team,
        "bowling_team": bowling_team,
        "batting_team_win_probability_pct": (
            round(win_probability * 100.0, 1) if win_reliable else None
        ),
        "bowling_team_win_probability_pct": (
            round((1.0 - win_probability) * 100.0, 1) if win_reliable else None
        ),
        "future_runs": round(future_runs, 1),
        "future_wickets": round(future_wickets, 1),
        "projected_innings_total": round(score + future_runs, 1),
        "confidence": confidence,
        "holdout": {
            "win_probability": win_holdout,
            "future_runs_mae": run_holdout.get("mae"),
            "future_wickets_mae": wicket_holdout.get("mae"),
        },
    }
