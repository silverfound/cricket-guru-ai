#!/usr/bin/env python3
"""Verify tuned CatBoost reproducibility and validation-only probability calibration."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rolling_origin_validation import date_windows, cat_frames
from scripts.train_finalized_candidate import REGULAR_PATH, CATEGORICAL_FEATURES, load_and_validate, feature_columns, recency_weight
from scripts.tune_catboost_validation import CONFIGS

OUT = Path("artifacts/candidates/tuned-catboost-verification/verification.json")
EPS = 1e-6

def clip(p):
    return np.clip(np.asarray(p, dtype=float), EPS, 1-EPS)

def logits(p):
    p=clip(p)
    return np.log(p/(1-p)).reshape(-1,1)

def metric_pack(y,p):
    p=clip(p)
    return {
        "accuracy":float(accuracy_score(y,p>=.5)),
        "log_loss":float(log_loss(y,p,labels=[0,1])),
        "brier":float(brier_score_loss(y,p)),
        "auc":float(roc_auc_score(y,p)) if len(np.unique(y))==2 else None,
        "ece_10_bins":ece(y,p),
        "calibration_bins":reliability(y,p),
    }

def ece(y,p):
    y=np.asarray(y); p=clip(p); total=len(y); out=0.0
    edges=np.linspace(0,1,11)
    for i in range(10):
        m=(p>=edges[i]) & ((p<edges[i+1]) if i<9 else (p<=edges[i+1]))
        if m.any(): out += m.sum()/total*abs(float(y[m].mean())-float(p[m].mean()))
    return float(out)

def reliability(y,p):
    y=np.asarray(y); p=clip(p); rows=[]
    edges=np.linspace(0,1,11)
    for i in range(10):
        m=(p>=edges[i]) & ((p<edges[i+1]) if i<9 else (p<=edges[i+1]))
        if m.any():
            rows.append({"bin_low":float(edges[i]),"bin_high":float(edges[i+1]),
                         "count":int(m.sum()),"mean_probability":float(p[m].mean()),
                         "observed_rate":float(y[m].mean())})
    return rows

def fit_platt(y,p):
    model=LogisticRegression(C=1e6,solver="lbfgs",max_iter=1000,random_state=42)
    model.fit(logits(p),y)
    return model

def main():
    from catboost import CatBoostClassifier
    df=load_and_validate(REGULAR_PATH,"regular")
    outputs=[]
    for fold,train,val,test in date_windows(df):
      for stage,post in (("pre_toss",False),("post_toss",True)):
        cols=feature_columns(df,post); cats=[c for c in cols if c in CATEGORICAL_FEATURES]
        xtr,xv=cat_frames(train,val,cols,cats)
        ytr=train["target_team1_won"].to_numpy(); yv=val["target_team1_won"].to_numpy()
        yt=test["target_team1_won"].to_numpy()
        weights=recency_weight(train["_parsed_date"])
        trials=[]
        for cfg in CONFIGS:
          model=CatBoostClassifier(iterations=600,learning_rate=cfg["learning_rate"],
            depth=cfg["depth"],l2_leaf_reg=cfg["l2_leaf_reg"],loss_function="Logloss",
            eval_metric="Logloss",random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
          model.fit(xtr,ytr,cat_features=cats,sample_weight=weights,eval_set=(xv,yv),
                    early_stopping_rounds=45,verbose=False)
          pv=model.predict_proba(xv)[:,1]
          trials.append({"config":cfg,"iterations":int(model.get_best_iteration()+1),
                         "validation_log_loss":float(log_loss(yv,clip(pv),labels=[0,1])),
                         "validation_probabilities":pv})
        chosen=min(trials,key=lambda t:t["validation_log_loss"])
        cfg=chosen["config"]; iterations=chosen["iterations"]
        # Platt calibrator is fitted only on the validation predictions from the train-only model.
        calibrator=fit_platt(yv,chosen["validation_probabilities"])
        dev=pd.concat([train,val]).sort_values(["_parsed_date","match_id"],kind="mergesort")
        xd,_=cat_frames(dev,dev,cols,cats); _,xt=cat_frames(dev,test,cols,cats)
        def refit_predict():
          m=CatBoostClassifier(iterations=iterations,learning_rate=cfg["learning_rate"],
            depth=cfg["depth"],l2_leaf_reg=cfg["l2_leaf_reg"],loss_function="Logloss",
            eval_metric="Logloss",random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
          m.fit(xd,dev["target_team1_won"].to_numpy(),cat_features=cats,
                sample_weight=recency_weight(dev["_parsed_date"]),verbose=False)
          return m.predict_proba(xt)[:,1]
        p1=refit_predict(); p2=refit_predict()
        delta=float(np.max(np.abs(p1-p2)))
        calibrated=calibrator.predict_proba(logits(p1))[:,1]
        outputs.append({
          "fold":fold,"stage":stage,"test_rows":len(test),
          "test_start":str(test["_parsed_date"].min().date()),
          "test_end":str(test["_parsed_date"].max().date()),
          "selected_config":cfg,"selected_iterations":iterations,
          "validation_log_loss_for_selected_config":chosen["validation_log_loss"],
          "reproducibility":{"max_absolute_probability_difference":delta,
             "identical_within_1e-12":bool(delta<=1e-12)},
          "raw_holdout":metric_pack(yt,p1),
          "platt_calibrated_holdout":metric_pack(yt,calibrated),
          "platt_parameters":{"intercept":float(calibrator.intercept_[0]),
                              "slope":float(calibrator.coef_[0][0])}
        })
    summary={}
    for stage in ("pre_toss","post_toss"):
      rows=[r for r in outputs if r["stage"]==stage]
      n=sum(r["test_rows"] for r in rows)
      summary[stage]={}
      for key in ("raw_holdout","platt_calibrated_holdout"):
        summary[stage][key]={}
        for metric in ("accuracy","log_loss","brier","auc","ece_10_bins"):
          vals=[(r["test_rows"],r[key][metric]) for r in rows if r[key][metric] is not None]
          summary[stage][key][metric]=float(sum(k*v for k,v in vals)/sum(k for k,v in vals)) if vals else None
      summary[stage]["all_folds_reproducible"]=all(r["reproducibility"]["identical_within_1e-12"] for r in rows)
    report={
      "purpose":"Re-select CatBoost settings using validation log-loss only in each chronological fold; fit Platt calibration on validation predictions only; refit selected model on train+validation; evaluate raw and calibrated probabilities on disjoint test folds once. Refit twice to check deterministic prediction reproducibility.",
      "calibration_method":"Platt sigmoid on validation logits; holdout labels are not used to fit calibrator.",
      "fold_count":3,"summary":summary,"fold_results":outputs
    }
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__=="__main__": main()
