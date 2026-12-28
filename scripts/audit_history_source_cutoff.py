#!/usr/bin/env python3
"""Audit strict prior-date reconstruction and Cricsheet raw JSON metadata coverage.

This is research-only and read-only. It never edits model-ready CSVs or model files.
"""
from __future__ import annotations
import argparse, json, math, re, zipfile
from collections import defaultdict
from pathlib import Path
import pandas as pd

CSV_DEFAULT = Path("data/model_ready/regular/match_winner_model_ready_v4.csv")
RAW_ROOT_DEFAULT = Path("data/raw/cricsheet")
REPORT = Path("artifacts/candidates/source-history-audit/source_history_audit.json")
FIELDS = [
    "h2h_team1_win_pct_before", "h2h_matches_before",
    "venue_first_innings_avg_before", "venue_second_innings_avg_before",
    "venue_matches_before", "toss_choice_win_pct_before",
]
TOL = 1e-8

def norm(v):
    return str(v).strip().lower() if pd.notna(v) else ""

def strict_prior_date_rebuild(df):
    required = {"match_id","date","format","gender","team1","team2","winner","venue",
                "first_innings_runs","second_innings_runs","toss_winner","toss_decision"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Required source-summary columns missing: {missing}")
    x = df.copy()
    x["_day"] = pd.to_datetime(x["date"], errors="coerce").dt.normalize()
    if x["_day"].isna().any():
        raise ValueError("Invalid dates prevent a strict cutoff audit.")
    x = x.sort_values(["_day","match_id"], kind="mergesort")
    values = {f: {} for f in FIELDS}
    h2h = defaultdict(list)
    venue_first, venue_second = defaultdict(list), defaultdict(list)
    venue_count = defaultdict(int)
    toss_decisions = defaultdict(list)
    # Freeze all features for a date before adding any result from that date.
    for day, rows in x.groupby("_day", sort=True):
        for idx, r in rows.iterrows():
            fmt, gender = norm(r["format"]), norm(r["gender"])
            t1, t2, venue = norm(r["team1"]), norm(r["team2"]), norm(r["venue"])
            hkey = (fmt, gender, *sorted((t1,t2)))
            meetings = h2h[hkey]
            values["h2h_matches_before"][idx] = len(meetings)
            values["h2h_team1_win_pct_before"][idx] = (
                sum(w == t1 for w in meetings) / len(meetings) if meetings else math.nan
            )
            vkey = (fmt, gender, venue)
            values["venue_matches_before"][idx] = venue_count[vkey]
            values["venue_first_innings_avg_before"][idx] = (
                sum(venue_first[vkey])/len(venue_first[vkey]) if venue_first[vkey] else math.nan
            )
            values["venue_second_innings_avg_before"][idx] = (
                sum(venue_second[vkey])/len(venue_second[vkey]) if venue_second[vkey] else math.nan
            )
            decision = norm(r["toss_decision"])
            dkey = (fmt, gender, decision)
            outcomes = toss_decisions[dkey]
            values["toss_choice_win_pct_before"][idx] = (
                sum(outcomes)/len(outcomes) if outcomes else math.nan
            ) if decision else math.nan
        for _, r in rows.iterrows():
            fmt, gender = norm(r["format"]), norm(r["gender"])
            t1, t2, winner, venue = norm(r["team1"]), norm(r["team2"]), norm(r["winner"]), norm(r["venue"])
            if winner not in (t1,t2):
                continue
            h2h[(fmt,gender,*sorted((t1,t2)))].append(winner)
            vkey=(fmt,gender,venue)
            a=pd.to_numeric(pd.Series([r["first_innings_runs"]]),errors="coerce").iloc[0]
            b=pd.to_numeric(pd.Series([r["second_innings_runs"]]),errors="coerce").iloc[0]
            if pd.notna(a): venue_first[vkey].append(float(a))
            if pd.notna(b): venue_second[vkey].append(float(b))
            venue_count[vkey] += 1
            decision=norm(r["toss_decision"]); toss_winner=norm(r["toss_winner"])
            if decision and toss_winner in (t1,t2):
                toss_decisions[(fmt,gender,decision)].append(int(toss_winner==winner))
    return x, values

def compare_rebuilt(df, rebuilt):
    results={}
    for field in FIELDS:
        if field not in df.columns:
            results[field]={"status":"FAIL","reason":"field missing from model-ready CSV"}
            continue
        actual=pd.to_numeric(df[field],errors="coerce")
        expected=pd.Series(rebuilt[field],index=df.index,dtype="float64")
        both_missing=actual.isna() & expected.isna()
        both_values=actual.notna() & expected.notna()
        equal=both_missing | (both_values & ((actual-expected).abs()<=TOL))
        bad=~equal
        ids=df.loc[bad,"match_id"].astype(str).head(30).tolist()
        results[field]={
            "status":"PASS" if not bad.any() else "FAIL",
            "rows_compared":int(len(df)),
            "actual_non_null":int(actual.notna().sum()),
            "rebuilt_non_null":int(expected.notna().sum()),
            "mismatch_count":int(bad.sum()),
            "mismatch_match_ids_sample":ids,
            "formula":"strict prior-calendar-date only; same-day results are added only after all same-day features are frozen"
        }
    return results

def iter_raw_json(root: Path, zip_path: Path|None):
    if root.exists():
        for p in sorted(root.rglob("*.json")):
            try:
                yield p.stem, json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    if zip_path and zip_path.is_file():
        with zipfile.ZipFile(zip_path) as z:
            for n in z.namelist():
                if n.lower().endswith(".json"):
                    try:
                        with z.open(n) as f:
                            yield Path(n).stem, json.loads(f.read().decode("utf-8"))
                    except Exception:
                        continue

def scan_raw_source(root, zip_path, csv_df):
    records=list(iter_raw_json(root,zip_path))
    if not records:
        return {
            "status":"NOT_VERIFIED",
            "raw_json_files_found":0,
            "reason":"No raw Cricsheet JSON directory/archive was present. The tracked data/finalized/manifest.json lists processed CSV/PKL outputs only; it does not identify or contain raw JSON files.",
            "raw_fields":{},
            "export_fields":{c: (int(csv_df[c].notna().sum()) if c in csv_df else None)
                             for c in ["outcome_method","toss_decision","toss_winner","outcome_by_runs","outcome_by_wickets"]},
        }
    counts=defaultdict(int); values=defaultdict(set); ids_by_flag=defaultdict(list)
    csv_ids=set(csv_df["match_id"].astype(str))
    raw_ids=set()
    rain_keys=set()
    for mid,obj in records:
        raw_ids.add(str(mid))
        info=obj.get("info") or {}
        outcome=info.get("outcome") or {}
        toss=info.get("toss") or {}
        innings=obj.get("innings") or []
        method=outcome.get("method")
        result=outcome.get("result")
        if method is not None: counts["outcome.method_present"]+=1; values["outcome.method"].add(str(method))
        if result is not None: counts["outcome.result_present"]+=1; values["outcome.result"].add(str(result))
        if outcome.get("by") is not None: counts["outcome.by_present"]+=1
        if toss.get("decision") is not None: counts["toss.decision_present"]+=1; values["toss.decision"].add(str(toss["decision"]))
        if toss.get("winner") is not None: counts["toss.winner_present"]+=1
        if any(isinstance(i,dict) and i.get("super_over") is True for i in innings):
            counts["innings.super_over_true"]+=1; ids_by_flag["super_over"].append(str(mid))
        if str(result).lower() in ("tie","no result","no_result"):
            counts["outcome.result_tie_or_no_result"]+=1; ids_by_flag["tie_or_no_result"].append(str(mid))
        # Preserve all raw key names containing rain/weather/abandon, wherever nested.
        def walk(v):
            if isinstance(v,dict):
                for k,val in v.items():
                    if re.search(r"rain|weather|abandon|washout",str(k),re.I): rain_keys.add(str(k))
                    walk(val)
            elif isinstance(v,list):
                for val in v: walk(val)
        walk(obj)
    return {
        "status":"AVAILABLE",
        "raw_json_files_found":len(records),
        "raw_ids_matching_csv":len(raw_ids & csv_ids),
        "raw_ids_not_in_csv":len(raw_ids-csv_ids),
        "csv_ids_without_raw_json":len(csv_ids-raw_ids),
        "raw_fields":{
            "counts":dict(counts),
            "distinct_outcome_method_values":sorted(values["outcome.method"]),
            "distinct_outcome_result_values":sorted(values["outcome.result"]),
            "distinct_toss_decision_values":sorted(values["toss.decision"]),
            "rain_weather_abandon_key_names":sorted(rain_keys),
            "flagged_match_ids":dict(ids_by_flag),
        },
        "export_fields":{c: (int(csv_df[c].notna().sum()) if c in csv_df else None)
                         for c in ["outcome_method","toss_decision","toss_winner","outcome_by_runs","outcome_by_wickets"]},
        "interpretation":"Raw JSON key presence and values are measured separately from model-ready CSV export coverage. Missing export columns/values are evidence of export loss only when the matching raw records and match IDs are available."
    }

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--csv",type=Path,default=CSV_DEFAULT)
    ap.add_argument("--raw-json-root",type=Path,default=RAW_ROOT_DEFAULT)
    ap.add_argument("--raw-json-zip",type=Path,default=None)
    args=ap.parse_args()
    df=pd.read_csv(args.csv)
    # Preserve original index alignment for comparison.
    source, rebuilt=strict_prior_date_rebuild(df)
    # Rebuild map indexed by the original CSV row index.
    rebuilt_map={f:pd.Series(source.index.map(lambda i: rebuilt[f][i]),index=source.index) for f in FIELDS}
    history=compare_rebuilt(source,rebuilt_map)
    history_clean=all(v.get("status")=="PASS" for v in history.values())
    raw=scan_raw_source(args.raw_json_root,args.raw_json_zip,source)
    report={
        "purpose":"Read-only audit. No input data, model, or production artifact is modified.",
        "dataset":{"path":str(args.csv),"rows":len(source),"date_min":str(pd.to_datetime(source.date).min().date()),"date_max":str(pd.to_datetime(source.date).max().date())},
        "history_rebuild":{
            "method":"Recomputed from match-ready match outcomes with strict previous-calendar-date cutoff; all matches on the same date are evaluated before any same-day result enters history.",
            "scope":"format + gender + H2H pair / venue / toss-decision group",
            "fields":history,
            "six_field_rebuild_status":"VERIFIED" if history_clean else "NOT_VERIFIED",
            "caveat":"A PASS verifies these exact feature values against the documented reconstruction formula. It does not prove upstream source authenticity; raw Cricsheet JSON/manifest provenance is reported separately."
        },
        "cricsheet_raw_source":raw,
        "overall_source_provenance":"VERIFIED" if history_clean and raw.get("status")=="AVAILABLE" and raw.get("raw_ids_matching_csv",0)>0 else "NOT_VERIFIED",
    }
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    REPORT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
