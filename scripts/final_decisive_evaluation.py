#!/usr/bin/env python3
"""One decisive, untouched chronological holdout evaluation for CatBoost candidates."""
from __future__ import annotations
import json, sys
import joblib
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rolling_origin_validation import cat_frames
from scripts.train_finalized_candidate import (
    REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, recency_weight,
)
from scripts.tune_catboost_validation import CONFIGS

OUT = Path("artifacts/final-decisive-evaluation/final_report.json")
EPS = 1e-6

def clip(p):
    return np.clip(np.asarray(p, dtype=float), EPS, 1-EPS)

def metrics(y, p):
    y=np.asarray(y); p=clip(p)
    return {
        "rows": int(len(y)),
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0,1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }

def split_once(df):
    dates=np.array(sorted(df["_parsed_date"].dt.normalize().unique()))
    if len(dates)<20: raise ValueError("Not enough unique match dates for final four-way split.")
    i1,i2,i3=(int(len(dates)*.70),int(len(dates)*.80),int(len(dates)*.90))
    groups=[dates[:i1],dates[i1:i2],dates[i2:i3],dates[i3:]]
    parts=[df[df["_parsed_date"].dt.normalize().isin(g)].copy() for g in groups]
    names=("train","selection","calibration","final_test")
    for name,p in zip(names,parts):
        if p.empty or p["target_team1_won"].nunique()!=2:
            raise ValueError(f"{name} split is empty or does not contain both outcome classes.")
    for a,b in zip(parts,parts[1:]):
        if a["_parsed_date"].max() >= b["_parsed_date"].min():
            raise AssertionError("Chronological partitions overlap.")
    return parts

def subgroup_report(df, y, p):
    out={}
    for col in ("format","gender"):
        if col not in df: continue
        out[col]={}
        for key,idx in df.groupby(col,dropna=False).groups.items():
            loc=df.index.get_indexer(idx)
            if len(loc)>=30 and len(np.unique(y[loc]))==2:
                out[col][str(key)]=metrics(y[loc],p[loc])
    if "format" in df and "gender" in df:
        out["format_gender"]={}
        for (fmt,gender),idx in df.groupby(["format","gender"],dropna=False).groups.items():
            loc=df.index.get_indexer(idx)
            if len(loc)>=30 and len(np.unique(y[loc]))==2:
                out["format_gender"][f"{fmt} | {gender}"]=metrics(y[loc],p[loc])
    return out

def main():
    from catboost import CatBoostClassifier
    df=load_and_validate(REGULAR_PATH,"regular")
    train,selection,calibration,test=split_once(df)
    ytr=train["target_team1_won"].to_numpy()
    ys=selection["target_team1_won"].to_numpy()
    yc=calibration["target_team1_won"].to_numpy()
    yt=test["target_team1_won"].to_numpy()
    prevalence=float(pd.concat([train["target_team1_won"],selection["target_team1_won"],calibration["target_team1_won"]]).mean())
    report={
      "decision":"PASS only if both pre_toss and post_toss clear all locked gates: test accuracy >= 0.60, AUC >= 0.60, and calibrated log_loss at least 0.01 below the constant-prevalence baseline. Otherwise REJECT for production.",
      "method":"One chronological 70/10/10/10 split by unique match date. Config selection uses selection only; Platt calibration uses calibration only; final test is latest 10%, never used for fitting, selection, early stopping, or calibration. No production files are read for writing or modified.",
      "dataset_rows":int(len(df)),
      "partitions":{},
      "stages":{},
    }
    for name,p in zip(("train","selection","calibration","final_test"),(train,selection,calibration,test)):
        report["partitions"][name]={"rows":int(len(p)),"first_date":str(p["_parsed_date"].min().date()),"last_date":str(p["_parsed_date"].max().date())}
    for stage,post in (("pre_toss",False),("post_toss",True)):
        cols=feature_columns(df,post)
        cats=[c for c in cols if c in CATEGORICAL_FEATURES]
        xtr,xs=cat_frames(train,selection,cols,cats)
        trials=[]
        for cfg in CONFIGS:
            m=CatBoostClassifier(iterations=600,learning_rate=cfg["learning_rate"],depth=cfg["depth"],
                l2_leaf_reg=cfg["l2_leaf_reg"],loss_function="Logloss",eval_metric="Logloss",
                random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
            m.fit(xtr,ytr,cat_features=cats,sample_weight=recency_weight(train["_parsed_date"]),
                  eval_set=(xs,ys),early_stopping_rounds=45,verbose=False)
            ps=m.predict_proba(xs)[:,1]
            trials.append({"config":cfg,"iterations":int(m.get_best_iteration()+1),
                           "selection_log_loss":float(log_loss(ys,clip(ps),labels=[0,1]))})
        chosen=min(trials,key=lambda z:z["selection_log_loss"])
        cfg=chosen["config"]; iterations=chosen["iterations"]
        final=CatBoostClassifier(iterations=iterations,learning_rate=cfg["learning_rate"],depth=cfg["depth"],
            l2_leaf_reg=cfg["l2_leaf_reg"],loss_function="Logloss",eval_metric="Logloss",
            random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
        final.fit(xtr,ytr,cat_features=cats,sample_weight=recency_weight(train["_parsed_date"]),verbose=False)
        xc,_=cat_frames(calibration,calibration,cols,cats)
        pc=final.predict_proba(xc)[:,1]
        calibrator=LogisticRegression(C=1e6,solver="lbfgs",max_iter=1000,random_state=42)
        calibrator.fit(np.log(clip(pc)/(1-clip(pc))).reshape(-1,1),yc)
        xt,_=cat_frames(test,test,cols,cats)
        pt=final.predict_proba(xt)[:,1]
        pcal=calibrator.predict_proba(np.log(clip(pt)/(1-clip(pt))).reshape(-1,1))[:,1]
        base=np.full(len(test),prevalence,dtype=float)
        raw_test=metrics(yt,pt); calibrated_test=metrics(yt,pcal); baseline_test=metrics(yt,base)
        passed=(calibrated_test["accuracy"]>=.60 and calibrated_test["auc"] is not None
                and calibrated_test["auc"]>=.60
                and calibrated_test["log_loss"]<=baseline_test["log_loss"]-.01)
        report["stages"][stage]={
          "features":cols,"categorical_features":cats,"selected_config":cfg,"iterations":iterations,
          "selection_trials":[{k:v for k,v in t.items()} for t in trials],
          "calibration_rows":int(len(calibration)),
          "calibration_raw_log_loss":float(log_loss(yc,clip(pc),labels=[0,1])),
          "calibration_platt_log_loss":float(log_loss(yc,clip(calibrator.predict_proba(np.log(clip(pc)/(1-clip(pc))).reshape(-1,1))[:,1]),labels=[0,1])),
          "untouched_test_raw":raw_test,"untouched_test_calibrated":calibrated_test,
          "untouched_test_prevalence_baseline":baseline_test,
          "test_subgroups":subgroup_report(test.reset_index(drop=True),yt,pcal),
          "passes_locked_gate":bool(passed),
          "saved_candidate_bundle":"not exported; this run is an evaluation decision, not a production deployment",
        }
        if passed:
            bundle_dir=Path("artifacts/final-decisive-evaluation")/stage
            bundle_dir.mkdir(parents=True,exist_ok=True)
            bundle={
                "artifact_type":"cricket_guru_final_holdout_catboost_bundle",
                "artifact_version":1,"stage":stage,"model":final,"calibrator":calibrator,
                "feature_columns":cols,"categorical_features":cats,
                "categorical_missing_token":"__MISSING__","target":"target_team1_won",
                "positive_class":"team1_wins","selected_config":cfg,"iterations":iterations,
                "train_window":report["partitions"]["train"],
                "selection_window":report["partitions"]["selection"],
                "calibration_window":report["partitions"]["calibration"],
                "final_test_window":report["partitions"]["final_test"],
                "test_metrics":calibrated_test,
                "production_status":"candidate_only; integration review required",
            }
            bundle_path=bundle_dir/"model_bundle.joblib"
            joblib.dump(bundle,bundle_path,compress=3)
            report["stages"][stage]["runtime_bundle"]=str(bundle_path)
    report["final_decision"]="APPROVE_CANDIDATE_FOR_INTEGRATION_REVIEW" if all(v["passes_locked_gate"] for v in report["stages"].values()) else "REJECT_NOT_PRODUCTION_READY"
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__=="__main__": main()
