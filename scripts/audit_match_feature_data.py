#!/usr/bin/env python3
"""Read-only exact match-data counters and conservative history cutoff audit."""
from __future__ import annotations
import json, re
from pathlib import Path
import pandas as pd

FILES = {
    "regular": Path("data/model_ready/regular/match_winner_model_ready_v4.csv"),
    "hundred": Path("data/model_ready/hundred/hundred_match_model_ready_v2.csv"),
}
STATUS_CANDIDATES = ["status", "match_status", "completion_status", "is_complete", "completed"]
METHOD_CANDIDATES = ["outcome_method", "result", "outcome", "match_result", "method"]
INNINGS_FIELDS = ["first_innings_runs", "first_innings_wickets", "first_innings_balls",
                  "second_innings_runs", "second_innings_wickets", "second_innings_balls"]
TEAM_PAIRS = [
    ("team1_strength_before", "team2_strength_before"),
    ("team1_recent_form_5_before", "team2_recent_form_5_before"),
    ("team1_prior_bowl_matches_before", "team2_prior_bowl_matches_before"),
    ("team1_prior_bowl_wickets_before", "team2_prior_bowl_wickets_before"),
    ("team1_prior_team_bowling_avg_before", "team2_prior_team_bowling_avg_before"),
    ("team1_prior_team_bowling_economy_before", "team2_prior_team_bowling_economy_before"),
    ("team1_prior_team_bowling_strike_rate_before", "team2_prior_team_bowling_strike_rate_before"),
    ("team1_bat_first_avg_before", "team2_bat_first_avg_before"),
    ("team1_bat_second_avg_before", "team2_bat_second_avg_before"),
    ("team1_bat_first_win_pct_before", "team2_bat_first_win_pct_before"),
    ("team1_bat_second_win_pct_before", "team2_bat_second_win_pct_before"),
    ("team1_venue_win_pct_before", "team2_venue_win_pct_before"),
]

def norm(s):
    return s.astype("string").fillna("").str.strip().str.lower()

def flag_ids(df, mask):
    return df.loc[mask.fillna(False), "match_id"].astype(str).tolist()

def summarize(label, path):
    df = pd.read_csv(path)
    required = {"match_id", "date", "team1", "team2", "format", "gender", "venue", "winner"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{label}: required columns missing: {missing}")
    dates = pd.to_datetime(df.date, errors="coerce")
    dup_mask = df.match_id.notna() & df.match_id.duplicated(keep=False)
    mismatch = df.winner.isna() | ~(df.winner.eq(df.team1) | df.winner.eq(df.team2))
    gender = norm(df.gender)
    male = gender.isin(["male", "men", "m"])
    female = gender.isin(["female", "women", "f"])
    method_cols = [c for c in METHOD_CANDIDATES if c in df.columns]
    method = (df[method_cols].astype("string").fillna("").agg(" ".join, axis=1)
              if method_cols else pd.Series("", index=df.index))
    method_n = norm(method)
    method_coverage = int(method_n.ne("").sum())
    method_status = ("VERIFIED" if method_coverage == len(df) else
                     ("PARTIAL" if method_coverage else "NOT VERIFIED"))
    dls = method_n.str.contains(r"\bdls\b|\bd\s*/\s*l\b|duckworth|lewis|stern", regex=True)
    rain = method_n.str.contains(r"rain|weather|abandon|washed|no.?result", regex=True)
    tie = method_n.str.contains(r"\btie\b|super.?over|bowl.?out", regex=True)
    status_cols = [c for c in STATUS_CANDIDATES if c in df.columns]
    if status_cols:
        status_text = norm(df[status_cols[0]])
        incomplete = status_text.str.contains(r"incomplete|abandon|no.?result|cancel|not.?complete", regex=True)
        if df[status_cols[0]].dtype == bool:
            incomplete = ~df[status_cols[0]].fillna(False)
        incomplete_evidence = "explicit status field: " + status_cols[0]
        incomplete_verified = True
    elif all(c in df.columns for c in INNINGS_FIELDS):
        incomplete = df[INNINGS_FIELDS].isna().any(axis=1)
        incomplete_evidence = "missing first/second innings summary fields; does not detect every truncated innings"
        incomplete_verified = False
    else:
        incomplete = pd.Series(False, index=df.index)
        incomplete_evidence = "no explicit completion status or complete innings summary"
        incomplete_verified = False

    history_cols = [c for c in df.columns if c.endswith("_before")]
    # Verify that same-day matches cannot disagree about the same team's side-specific
    # pre-match history values. This is a diagnostic, not proof of source provenance.
    consistency = {}
    if "team1" in df and "team2" in df:
        for left, right in TEAM_PAIRS:
            if left not in df or right not in df:
                continue
            records = []
            scope_cols = [c for c in ["format", "gender", "history_scope_category"] if c in df.columns]
            if "venue" in left:
                scope_cols += [c for c in ["venue"] if c in df.columns]
            columns = ["date", "team"] + scope_cols + ["value"]
            for idx, row in df.iterrows():
                day = dates.iloc[idx].normalize() if pd.notna(dates.iloc[idx]) else pd.NaT
                scope = [str(row[c]) for c in scope_cols]
                records.append(tuple([day, str(row.team1)] + scope + [row[left]]))
                records.append(tuple([day, str(row.team2)] + scope + [row[right]]))
            tmp = pd.DataFrame(records, columns=columns).dropna(subset=["date"])
            group_cols = ["date", "team"] + scope_cols
            counts = tmp.groupby(group_cols, dropna=False).value.nunique(dropna=False)
            bad = int((counts > 1).sum())
            consistency[f"{left}|{right}"] = {"same_day_team_value_conflict_groups": bad,
                                               "status": "PASS" if bad == 0 else "FAIL"}
    feature_generation_sources = [
        p for p in [Path("scripts/build_match_features.py"), Path("scripts/prepare_match_features.py"),
                    Path("scripts/generate_model_ready_data.py")]
        if p.exists()
    ]
    cutoff_status = "PARTIAL" if consistency else "NOT VERIFIED"
    if not feature_generation_sources:
        cutoff_status = "NOT VERIFIED"
    return {
        "rows": int(len(df)),
        "gender_counts": {
            "male": int(male.sum()), "female": int(female.sum()),
            "other_or_unrecognized": int((~male & ~female).sum()),
            "unrecognized_gender_match_ids": df.loc[~male & ~female, "match_id"].astype(str).tolist()
        },
        "event_counts": {
            "method_metadata_nonblank_rows": method_coverage,
            "method_metadata_coverage_pct": round(100 * method_coverage / len(df), 2) if len(df) else 0.0,
            "dls": {"count": int(dls.sum()), "match_ids": flag_ids(df, dls),
                    "status": method_status},
            "rain_affected": {"count": int(rain.sum()), "match_ids": flag_ids(df, rain),
                              "status": method_status},
            "tie_or_super_over": {"count": int(tie.sum()), "match_ids": flag_ids(df, tie),
                                  "status": method_status},
            "incomplete": {"count": int(incomplete.sum()), "match_ids": flag_ids(df, incomplete),
                           "status": "VERIFIED" if incomplete_verified else "NOT VERIFIED",
                           "evidence": incomplete_evidence}
        },
        "integrity": {
            "duplicate_match_id_rows": int(dup_mask.sum()),
            "duplicate_match_ids": sorted(df.loc[dup_mask, "match_id"].astype(str).unique().tolist()),
            "winner_team_mismatch_count": int(mismatch.sum()),
            "winner_team_mismatch_match_ids": flag_ids(df, mismatch),
            "same_team_rows": int(df.team1.eq(df.team2).sum()),
            "invalid_dates": int(dates.isna().sum())
        },
        "history_cutoff_audit": {
            "history_before_columns": history_cols,
            "history_before_column_count": len(history_cols),
            "same_day_team_history_consistency": consistency,
            "feature_generation_source_files_found": [str(p) for p in feature_generation_sources],
            "same_day_and_future_source_provenance": cutoff_status,
            "explanation": "Same-day consistency is a diagnostic only. The regular *_before columns are precomputed in CSV; their generator/source code was not found in the repository, so strict prior-date provenance and absence of future-match mixing cannot be certified."
        },
        "date_range": [str(dates.min().date()), str(dates.max().date())] if dates.notna().any() else None
    }

def main():
    report = {
        "purpose": "Read-only audit. Counts are derived from available CSV columns; categories lacking source metadata are explicitly NOT VERIFIED.",
        "datasets": {name: summarize(name, path) for name, path in FILES.items()},
        "player_feature_coverage": player_coverage_audit()
    }
    out = Path("artifacts/candidates/data-feature-audit/feature_data_audit.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))



PLAYER_DATASETS = {
    "batter_bowler_matchup": (
        Path("data/finalized/batter_bowler_matchup_v1/batter_bowler_historical_features_v1.csv"),
        ["match_id", "match_date", "scope", "gender", "match_type", "batter", "bowler",
         "prior_pair_matches", "prior_balls_faced"],
    ),
    "batter_pace_spin": (
        Path("data/finalized/pace_spin_performance_v1/batter_vs_pace_spin_match_v1.csv"),
        ["match_id", "date", "gender", "format", "venue", "scope", "player_key", "player_name"],
    ),
    "bowler_pace_spin": (
        Path("data/finalized/pace_spin_performance_v1/bowler_pace_spin_match_v1.csv"),
        ["match_id", "date", "gender", "format", "venue", "scope", "player_key", "player_name"],
    ),
}

def clean_id(series):
    return (series.astype("string").fillna("").str.strip()
            .str.replace(r"\.0$", "", regex=True))

def player_feature_coverage(label, train_path):
    train = pd.read_csv(train_path, usecols=["match_id", "date", "gender", "format", "venue"])
    train["match_id"] = clean_id(train["match_id"])
    train = train[train.match_id.ne("")].drop_duplicates("match_id")
    train["gender_key"] = norm(train["gender"])
    train["format_key"] = norm(train["format"])
    result = {
        "training_matches": int(len(train)),
        "sources": {},
        "by_gender_format": {},
        "interpretation": "Exact match_id overlap only. No fuzzy player identity merges or inferred lineup membership."
    }
    for group, rows in train.groupby(["gender_key", "format_key"], dropna=False):
        result["by_gender_format"][f"{group[0]}|{group[1]}"] = {"matches": int(len(rows))}
    for name, (path, columns) in PLAYER_DATASETS.items():
        if not path.exists():
            result["sources"][name] = {"status": "MISSING"}
            continue
        source = pd.read_csv(path, usecols=columns, low_memory=False)
        source["match_id"] = clean_id(source["match_id"])
        source = source[source.match_id.ne("")]
        source_ids = set(source["match_id"].unique())
        matched = train[train.match_id.isin(source_ids)]
        source_match_count = len(source_ids)
        player_keys = source["player_key"].nunique() if "player_key" in source else None
        if "player_key" in source:
            match_player = source[["match_id", "player_key"]].dropna().drop_duplicates()
        elif {"batter", "bowler"}.issubset(source.columns):
            match_player = pd.concat([
                source[["match_id", "batter"]].rename(columns={"batter": "player"}),
                source[["match_id", "bowler"]].rename(columns={"bowler": "player"}),
            ]).dropna().drop_duplicates()
        else:
            match_player = pd.DataFrame()
        per_match = match_player.groupby("match_id").player.nunique() if "player" in match_player else (
            match_player.groupby("match_id").player_key.nunique() if "player_key" in match_player else pd.Series(dtype=int))
        matched_player_rows = source[source.match_id.isin(set(matched.match_id))]
        coverage = {
            "source_rows": int(len(source)),
            "source_unique_matches": int(source_match_count),
            "training_matches_with_exact_match_id": int(len(matched)),
            "training_match_coverage_pct": round(100 * len(matched) / len(train), 2) if len(train) else 0,
            "unique_player_keys_in_source": int(player_keys) if player_keys is not None else None,
            "unique_batters_in_source": int(source["batter"].nunique()) if "batter" in source else None,
            "unique_bowlers_in_source": int(source["bowler"].nunique()) if "bowler" in source else None,
            "matched_player_rows": int(len(matched_player_rows)),
            "median_distinct_players_per_matched_match": (
                float(per_match.reindex(matched.match_id).dropna().median()) if len(per_match.reindex(matched.match_id).dropna()) else None
            ),
        }
        if name == "batter_bowler_matchup":
            coverage["rows_with_prior_pair_history"] = int(pd.to_numeric(
                matched_player_rows["prior_pair_matches"], errors="coerce").fillna(0).gt(0).sum())
            coverage["distinct_pairs_with_prior_history"] = int(matched_player_rows.loc[
                pd.to_numeric(matched_player_rows["prior_pair_matches"], errors="coerce").fillna(0).gt(0),
                ["batter", "bowler"]].drop_duplicates().shape[0])
        result["sources"][name] = coverage
        for group, rows in train.groupby(["gender_key", "format_key"], dropna=False):
            ids = set(rows.match_id)
            hit = len(ids.intersection(source_ids))
            key = f"{group[0]}|{group[1]}"
            result["by_gender_format"][key][name] = {
                "matched_matches": int(hit),
                "coverage_pct": round(100 * hit / len(rows), 2) if len(rows) else 0,
            }
        if "venue" in source.columns:
            venue_report = {}
            for venue, rows in train.groupby("venue", dropna=False):
                ids = set(rows.match_id)
                hit = len(ids.intersection(source_ids))
                venue_report[str(venue)] = {
                    "training_matches": int(len(rows)),
                    "matched_matches": int(hit),
                    "coverage_pct": round(100 * hit / len(rows), 2) if len(rows) else 0,
                }
            result.setdefault("by_venue", {})[name] = venue_report
    return result

def player_coverage_audit():
    output = {}
    for name, path in FILES.items():
        output[name] = player_feature_coverage(name, path)
    activity_path = Path("data/finalized/player_activity_v1/active_players.csv")
    style_path = Path("data/finalized/pace_spin_features_v1/active_player_pace_spin_v1.csv")
    if activity_path.exists() and style_path.exists():
        activity = pd.read_csv(activity_path, usecols=["player_key", "gender"])
        styles = pd.read_csv(style_path, usecols=["player_key", "gender", "bowling_style_class"])
        a = set(zip(activity.player_key.astype(str), norm(activity.gender)))
        s = set(zip(styles.player_key.astype(str), norm(styles.gender)))
        output["player_registry"] = {
            "active_players": int(len(a)),
            "active_players_with_style_metadata": int(len(a & s)),
            "style_metadata_row_coverage_pct": round(100 * len(a & s) / len(a), 2) if a else 0,
            "known_pace_or_spin_style_players": int(styles.bowling_style_class.astype(str).str.upper().isin(["PACE", "SPIN"]).sum()),
            "known_pace_or_spin_style_pct_of_active_registry": round(100 * styles.bowling_style_class.astype(str).str.upper().isin(["PACE", "SPIN"]).sum() / len(a), 2) if a else 0,
            "unknown_or_mixed_style_players": int(styles.bowling_style_class.astype(str).str.upper().isin(["UNKNOWN", "MIXED"]).sum()),
            "identity_policy": "Name+gender keys remain provisional; no automatic merges."
        }
    return output

if __name__ == "__main__":
    main()
