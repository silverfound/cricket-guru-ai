#!/usr/bin/env python3
"""Three disjoint chronological test windows with reliability diagnostics."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_finalized_candidate import (
    REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate,
    feature_columns, prepare_matrix, prepare_holdout_matrix, recency_weight,
)
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

OUT = Path("artifacts/candidates/rolling-origin/rolling_origin.json")

def metrics(y, p):
    p = np.clip(np.asarray(p, dtype=float), 1e-7, 1-1e-7)
    return {"accuracy": float(accuracy_score(y, p >= .5)),
            "log_loss": float(log_loss(y, p, labels=[0, 1])),
            "brier": float(brier_score_loss(y, p)),
            "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None}

def reliability(y, p, bins=10):
    y = np.asarray(y, dtype=int)
    p = np.clip(np.asarray(p, dtype=float), 0, 1)
    edges = np.linspace(0, 1, bins + 1)
    rows, ece, mce = [], 0.0, 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & ((p < edges[i+1]) if i < bins-1 else (p <= edges[i+1]))
        n = int(mask.sum())
        if not n:
            rows.append({"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "count": 0,
                         "mean_predicted": None, "actual_win_rate": None, "abs_gap": None})
            continue
        pred, actual = float(p[mask].mean()), float(y[mask].mean())
        gap = abs(pred-actual)
        ece += n/len(y)*gap
        mce = max(mce, gap)
        rows.append({"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "count": n,
                     "mean_predicted": pred, "actual_win_rate": actual, "abs_gap": gap})
    return {"bins": rows, "ece": float(ece), "mce": float(mce),
            "brier_score": float(brier_score_loss(y, p)),
            "calibration_error_definition": "10-bin expected calibration error: sum(bin_fraction * abs(mean_probability - observed_positive_rate))"}

def cat_frames(source, other, columns, cat_cols):
    a, b = source[columns].copy(), other[columns].copy()
    for c in cat_cols:
        a[c] = a[c].astype("string").fillna("__MISSING__").astype(str)
        b[c] = b[c].astype("string").fillna("__MISSING__").astype(str)
    for c in columns:
        if c not in cat_cols:
            a[c] = pd.to_numeric(a[c], errors="coerce")
            b[c] = pd.to_numeric(b[c], errors="coerce")
    return a, b

def date_windows(df):
    dates = np.array(sorted(df["_parsed_date"].dt.normalize().dropna().unique()))
    specs = [(0.55,0.70,0.80),(0.65,0.80,0.90),(0.75,0.90,1.00)]
    for i,(tr,va,te) in enumerate(specs,1):
        a,b,c=[min(len(dates),int(np.floor(len(dates)*x))) for x in (tr,va,te)]
        td,vd,ed=dates[:a],dates[a:b],dates[b:c]
        if min(len(td),len(vd),len(ed)) == 0:
            raise ValueError(f"Fold {i} has an empty chronological partition")
        train=df[df["_parsed_date"].dt.normalize().isin(td)].copy()
        val=df[df["_parsed_date"].dt.normalize().isin(vd)].copy()
        test=df[df["_parsed_date"].dt.normalize().isin(ed)].copy()
        if train["_parsed_date"].max() >= val["_parsed_date"].min() or val["_parsed_date"].max() >= test["_parsed_date"].min():
            raise AssertionError(f"Fold {i} date leakage")
        yield i,train,val,test

def feature_variants(columns):
    removed={"event_name","source_city","competition","team1","team2","venue"}
    return {"full_audited":list(columns),
            "history_only_no_raw_identity_labels":[c for c in columns if c not in removed]}

def run():
    import lightgbm as lgb
    from catboost import CatBoostClassifier
    df=load_and_validate(REGULAR_PATH,"regular")
    outputs=[]
    for fold,train,val,test in date_windows(df):
        for stage,post in (("pre_toss",False),("post_toss",True)):
            all_cols=feature_columns(df,post)
            for variant,cols in feature_variants(all_cols).items():
                cats=[c for c in cols if c in CATEGORICAL_FEATURES]
                ytr=train.target_team1_won.to_numpy()
                yv=val.target_team1_won.to_numpy()
                yt=test.target_team1_won.to_numpy()
                weights=recency_weight(train["_parsed_date"])
                xtr,xv,catcols=prepare_matrix(train,val,cols)
                xt=prepare_holdout_matrix(train,test,cols)
                models=[]
                lgbm=lgb.LGBMClassifier(n_estimators=350,learning_rate=.04,max_depth=6,num_leaves=31,
                    subsample=.8,colsample_bytree=.8,random_state=42,n_jobs=1,verbose=-1)
                lgbm.fit(xtr,ytr,sample_weight=weights,eval_set=[(xv,yv)],
                    callbacks=[lgb.early_stopping(30,verbose=False),lgb.log_evaluation(0)],
                    categorical_feature=catcols)
                models.append(("LightGBM",lgbm.predict_proba(xv)[:,1],lgbm.predict_proba(xt)[:,1],
                               int(lgbm.best_iteration_ or 350)))
                cbtr,cbv=cat_frames(train,val,cols,cats)
                _,cbt=cat_frames(train,test,cols,cats)
                cb=CatBoostClassifier(iterations=350,learning_rate=.04,depth=6,loss_function="Logloss",
                    eval_metric="Logloss",random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
                cb.fit(cbtr,ytr,cat_features=cats,sample_weight=weights,eval_set=(cbv,yv),
                       early_stopping_rounds=30,verbose=False)
                models.append(("CatBoost",cb.predict_proba(cbv)[:,1],cb.predict_proba(cbt)[:,1],
                               int(cb.get_best_iteration()+1)))
                for name,pv,pt,best in models:
                    outputs.append({"fold":fold,"stage":stage,"features":variant,"model":name,
                        "feature_count":len(cols),"train_rows":len(train),"validation_rows":len(val),
                        "test_rows":len(test),"train_end":str(train["_parsed_date"].max().date()),
                        "validation_start":str(val["_parsed_date"].min().date()),
                        "validation_end":str(val["_parsed_date"].max().date()),
                        "test_start":str(test["_parsed_date"].min().date()),
                        "test_end":str(test["_parsed_date"].max().date()),"best_iteration":best,
                        "validation":metrics(yv,pv),"test":metrics(yt,pt),
                        "test_reliability":reliability(yt,pt)})
    return {"purpose":"Three expanding-window chronological folds. Test windows are disjoint. Regular dataset only.",
            "folds":3,"test_windows_disjoint":True,"reliability_bins":10,
            "feature_variants":["full_audited","history_only_no_raw_identity_labels"],
            "results":outputs}

if __name__=="__main__":
    report=run()
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
