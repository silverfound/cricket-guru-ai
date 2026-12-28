#!/usr/bin/env python3
"""Audit match-ready feature provenance signals and coverage; no model training."""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd

FILES = {
    "regular": Path("data/model_ready/regular/match_winner_model_ready_v4.csv"),
    "hundred": Path("data/model_ready/hundred/hundred_match_model_ready_v2.csv"),
}
HISTORY_MARKERS = ("_before", "prior_", "recent_form", "h2h_", "strength")
LEGACY_UNVERIFIED = {
    "team1_strength", "team2_strength", "form_team1", "form_team2",
    "h2h_team1_win_pct", "team1_venue_win_pct", "team2_venue_win_pct",
}
TARGET_OR_OUTCOME = {
    "winner", "batting_team", "bowling_team", "first_innings_runs",
    "first_innings_wickets", "first_innings_balls", "second_innings_runs",
    "second_innings_wickets", "second_innings_balls", "outcome_method",
    "outcome_by_runs", "outcome_by_wickets", "player_of_match",
}

def summarize_frame(label: str, path: Path) -> dict:
    df = pd.read_csv(path)
    required = {"match_id", "date", "team1", "team2", "format", "gender", "venue", "winner"}
    missing_required = sorted(required - set(df.columns))
    if missing_required:
        raise ValueError(f"{label}: missing required columns {missing_required}")
    dates = pd.to_datetime(df["date"], errors="coerce")
    if dates.isna().any():
        raise ValueError(f"{label}: invalid match dates")
    if df["match_id"].isna().any() or df["match_id"].duplicated().any():
        raise ValueError(f"{label}: missing or duplicate match IDs")
    valid_winner = df["winner"].eq(df["team1"]) | df["winner"].eq(df["team2"])
    if not valid_winner.all():
        raise ValueError(f"{label}: {int((~valid_winner).sum())} winner/team identity mismatches")
    y = df["winner"].eq(df["team1"]).astype(int)
    hist = [c for c in df.columns if any(m in c.lower() for m in HISTORY_MARKERS)]
    numeric = [c for c in hist if pd.api.types.is_numeric_dtype(df[c])]
    features = {}
    for col in hist:
        s = pd.to_numeric(df[col], errors="coerce") if col in numeric else df[col]
        nonmissing = s.dropna()
        item = {
            "dtype": str(df[col].dtype),
            "non_null": int(s.notna().sum()),
            "coverage_pct": round(float(s.notna().mean() * 100), 2),
            "unique_non_null": int(nonmissing.nunique()),
        }
        if col in numeric and len(nonmissing):
            item.update({
                "min": float(nonmissing.min()),
                "median": float(nonmissing.median()),
                "max": float(nonmissing.max()),
                "zero_pct_of_non_null": round(float((nonmissing == 0).mean() * 100), 2),
            })
        features[col] = item
    slices = {}
    for keys in (["format"], ["gender"], ["competition"], ["format", "gender"]):
        name = "+".join(keys)
        rows = []
        for key, part in df.groupby(keys, dropna=False):
            if not isinstance(key, tuple):
                key = (key,)
            rows.append({
                "group": " | ".join(str(x) for x in key),
                "rows": int(len(part)),
                "team1_win_rate": round(float(part["winner"].eq(part["team1"]).mean()), 4),
                "first_date": str(pd.to_datetime(part["date"]).min().date()),
                "last_date": str(pd.to_datetime(part["date"]).max().date()),
            })
        slices[name] = rows
    legacy_present = sorted(LEGACY_UNVERIFIED & set(df.columns))
    selected_candidates = sorted(
        c for c in hist
        if c.endswith("_before") or c.startswith("prior_")
    )
    return {
        "rows": int(len(df)),
        "date_range": [str(dates.min().date()), str(dates.max().date())],
        "identity": {
            "unique_match_ids": int(df["match_id"].nunique()),
            "winner_team_alignment_failures": 0,
            "team1_team2_same_rows": int(df["team1"].eq(df["team2"]).sum()),
            "blank_venue_rows": int(df["venue"].isna().sum() + df["venue"].astype("string").str.strip().eq("").sum()),
        },
        "target_team1_win_rate": round(float(y.mean()), 4),
        "history_feature_coverage": features,
        "legacy_unverified_history_fields_not_safe_to_add": legacy_present,
        "strict_prior_match_fields_available": selected_candidates,
        "outcome_fields_present_but_must_not_be_features": sorted(TARGET_OR_OUTCOME & set(df.columns)),
        "subgroups": slices,
    }

def main():
    report = {
        "purpose": "Read-only data and feature-coverage audit. No fitting, no artifact/model writes, no production changes.",
        "datasets": {name: summarize_frame(name, path) for name, path in FILES.items()},
        "interpretation_rules": [
            "A field without explicit prior-match timing/provenance is not promoted into pre-match features.",
            "Coverage and non-zero variation must be reviewed before adding a history feature.",
            "Outcome/innings fields are audit-only and must never enter pre-match prediction inputs.",
            "Aggregate metrics must be supplemented by format/gender/competition slices."
        ],
    }
    out = Path("artifacts/candidates/data-feature-audit/feature_data_audit.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
