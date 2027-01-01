#!/usr/bin/env python3
"""Run regular-only CatBoost feature ablation only after source/cutoff audit passes."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.rolling_origin_validation import date_windows, cat_frames, metrics
from scripts.train_finalized_candidate import (
    REGULAR_PATH, HUNDRED_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, recency_weight,
)

AUDIT=Path("artifacts/candidates/source-history-audit/source_history_audit.json")
OUT=Path("artifacts/candidates/catboost-ablation/regular_ablation.json")
HUNDRED_NOTE=Path("artifacts/candidates/catboost-ablation/hundred_separate_research_note.json")
CONFIGS=[
    {"depth":4,"l2_leaf_reg":3},
    {"depth":4,"l2_leaf_reg":7},
    {"depth":5,"l2_leaf_reg":3},
    {"depth":5,"l2_leaf_reg":7},
    {"depth":6,"l2_leaf_reg":3},
    {"depth":6,"l2_leaf_reg":7},
]

def feature_sets(df, post):
    full=feature_columns(df,post)
    raw_identity={"event_name","source_city","competition","team1","team2","venue"}
    history=[c for c in full if c not in raw_identity]
    elo_form_names={
        "team1_strength_before","team2_strength_before",
        "team1_recent_form_5_before","team2_recent_form_5_before",
        "h2h_team1_win_pct_before","h2h_matches_before",
        "team1_venue_win_pct_before","team2_venue_win_pct_before",
        "team1_strength","team2_strength","form_team1","form_team2",
        "h2h_team1_win_pct",
    }
    elo_form=[c for c in full if c in elo_form_names]
    if not elo_form:
        raise ValueError("Elo/form feature group is empty.")
    return {"full_features":full,"history_only":history,"elo_form_only":elo_form}

def run():
    if not AUDIT.is_file():
        return {"status":"SKIPPED","reason":"Source-history audit report is missing; run scripts/audit_history_source_cutoff.py first."}
    audit=json.loads(AUDIT.read_text(encoding="utf-8"))
    history=audit.get("history_rebuild",{})
    fields=history.get("fields",{})
    all_six_pass=all(fields.get(f,{}).get("status")=="PASS" for f in (
        "h2h_team1_win_pct_before","h2h_matches_before",
        "venue_first_innings_avg_before","venue_second_innings_avg_before",
        "venue_matches_before","toss_choice_win_pct_before"))
    raw=audit.get("cricsheet_raw_source",{})
    if not all_six_pass or raw.get("status")!="AVAILABLE" or audit.get("overall_source_provenance")!="VERIFIED":
        return {
            "status":"SKIPPED",
            "reason":"Leakage gate failed closed. All six rebuild comparisons and matching raw Cricsheet JSON provenance must be VERIFIED before CatBoost ablation.",
            "six_field_rebuild_pass":all_six_pass,
            "raw_json_status":raw.get("status","NOT_VERIFIED"),
            "overall_source_provenance":audit.get("overall_source_provenance","NOT_VERIFIED")
        }

    df=load_and_validate(REGULAR_PATH,"regular")
    # The regular file must contain only ODI, T20I and approved T20 league routes.
    allowed={"odi","t20i","t20_league","t20 league","t20-league"}
    formats=df["format"].astype("string").str.strip().str.lower()
    unexpected=sorted(set(formats.dropna())-allowed)
    if unexpected:
        raise ValueError(f"Unexpected formats in regular dataset: {unexpected}")
    df=df.loc[formats.isin(allowed)].copy().reset_index(drop=True)
    results=[]
    for fold,train,val,test in date_windows(df):
        for stage,post in (("pre_toss",False),("post_toss",True)):
            variants=feature_sets(df,post)
            for variant,cols in variants.items():
                cats=[c for c in cols if c in CATEGORICAL_FEATURES]
                xtr,xv=cat_frames(train,val,cols,cats)
                ytr=train.target_team1_won.to_numpy()
                yv=val.target_team1_won.to_numpy()
                yt=test.target_team1_won.to_numpy()
                weights=recency_weight(train["_parsed_date"])
                trials=[]
                for cfg in CONFIGS:
                    model=CatBoostClassifier(
                        iterations=700,learning_rate=.04,depth=cfg["depth"],
                        l2_leaf_reg=cfg["l2_leaf_reg"],loss_function="Logloss",
                        eval_metric="Logloss",random_seed=42,thread_count=1,
                        verbose=False,allow_writing_files=False,
                    )
                    model.fit(xtr,ytr,cat_features=cats,sample_weight=weights,
                              eval_set=(xv,yv),early_stopping_rounds=50,verbose=False)
                    pv=model.predict_proba(xv)[:,1]
                    trials.append({"config":cfg,"best_iteration":int(model.get_best_iteration()+1),
                                   "validation":metrics(yv,pv)})
                chosen=min(trials,key=lambda t:t["validation"]["log_loss"])
                cfg=chosen["config"]
                dev=pd.concat([train,val]).sort_values(
                    ["_parsed_date","match_id"],kind="mergesort")
                xd,_=cat_frames(dev,dev,cols,cats)
                final=CatBoostClassifier(
                    iterations=chosen["best_iteration"],learning_rate=.04,
                    depth=cfg["depth"],l2_leaf_reg=cfg["l2_leaf_reg"],
                    loss_function="Logloss",eval_metric="Logloss",
                    random_seed=42,thread_count=1,verbose=False,
                    allow_writing_files=False,
                )
                final.fit(xd,dev.target_team1_won.to_numpy(),cat_features=cats,
                          sample_weight=recency_weight(dev["_parsed_date"]),verbose=False)
                _,xt=cat_frames(dev,test,cols,cats)
                pt=final.predict_proba(xt)[:,1]
                results.append({
                    "fold":fold,"stage":stage,"feature_variant":variant,
                    "feature_count":len(cols),"train_rows":len(train),
                    "validation_rows":len(val),"test_rows":len(test),
                    "test_start":str(test._parsed_date.min().date()),
                    "test_end":str(test._parsed_date.max().date()),
                    "selected_config":cfg,"selected_iteration":chosen["best_iteration"],
                    "validation_trials":trials,"test_metrics":metrics(yt,pt)
                })
    return {
        "status":"COMPLETED",
        "purpose":"Regular dataset only: CatBoost controlled ablation. Config selection uses validation log-loss; each chronological test window is scored once after refitting on train+validation.",
        "dataset_scope":["ODI","T20I","T20_LEAGUE"],
        "folds":3,"feature_variants":["full_features","history_only","elo_form_only"],
        "tuning":{"iterations_cap":700,"learning_rate":0.04,"depths":[4,5,6],
                  "l2_leaf_reg":[3,7],"early_stopping_rounds":50},
        "results":results
    }

def main():
    report=run()
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    hundred_note={
        "status":"SEPARATE_RESEARCH_ONLY_NOT_TRAINED",
        "dataset":"The Hundred",
        "source_path":str(HUNDRED_PATH),
        "reason":"Explicitly excluded from the Regular ODI/T20I/T20 league CatBoost ablation. It requires a separate sample-size and format-specific research design; no Hundred result is inferred from this run.",
        "next_gate":"Complete an independent Hundred source/cutoff audit and pre-register its own chronological validation before training."
    }
    HUNDRED_NOTE.parent.mkdir(parents=True,exist_ok=True)
    HUNDRED_NOTE.write_text(json.dumps(hundred_note,indent=2),encoding="utf-8")
    print(json.dumps({"regular_ablation":report,"hundred_note":hundred_note},indent=2))

if __name__=="__main__":
    main()
