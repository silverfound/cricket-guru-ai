#!/usr/bin/env python3
"""Measure memorization vs generalization on isolated chronological splits."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_finalized_candidate import (
    REGULAR_PATH, HUNDRED_PATH, CATEGORICAL_FEATURES, load_and_validate,
    chronological_train_validation_test_split, feature_columns, prepare_matrix,
    prepare_holdout_matrix, recency_weight,
)
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

OUT = Path("artifacts/candidates/training-diagnosis/training_diagnosis.json")

def score(y, p):
    p = np.clip(np.asarray(p, dtype=float), 1e-7, 1-1e-7)
    return {
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }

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

def evaluate(label, path, stage, post):
    import lightgbm as lgb
    from catboost import CatBoostClassifier
    from xgboost import XGBClassifier

    df = load_and_validate(path, label)
    train, val, test, _, _ = chronological_train_validation_test_split(df)
    columns = feature_columns(df, post)
    cats = [c for c in columns if c in CATEGORICAL_FEATURES]
    y = {k: v["target_team1_won"].to_numpy() for k,v in
         (("train",train),("validation",val),("holdout",test))}
    w = recency_weight(train["_parsed_date"])
    xtr, xval, _ = prepare_matrix(train, val, columns)
    xhold = prepare_holdout_matrix(train, test, columns)
    output = {
        "dataset": label, "stage": stage, "features": len(columns),
        "rows": {"train":len(train),"validation":len(val),"test":len(test), "holdout":len(test)},
        "dates": {"train_end":str(train["_parsed_date"].max().date()),
                  "validation_start":str(val["_parsed_date"].min().date()),
                  "validation_end":str(val["_parsed_date"].max().date()),
                  "test_start":str(test["_parsed_date"].min().date()),
                  "test_end":str(test["_parsed_date"].max().date()),
                  "holdout_start":str(test["_parsed_date"].min().date()),
                  "holdout_end":str(test["_parsed_date"].max().date())},
        "models": []
    }

    def add(name, model, predict_train, predict_val, predict_test, best_iteration=None):
        output["models"].append({
            "model":name, "best_iteration":best_iteration,
            "train":score(y["train"],predict_train),
            "validation":score(y["validation"],predict_val),
            "test":score(y["holdout"],predict_test),
            "holdout":score(y["holdout"],predict_test),
            "train_to_test_gap": {
                metric: round(score(y["train"], predict_train)[metric] - score(y["holdout"], predict_test)[metric], 6)
                for metric in ("accuracy", "log_loss", "brier", "auc")
            },
        })

    lgbm = lgb.LGBMClassifier(n_estimators=350,learning_rate=.04,max_depth=6,
        num_leaves=31,subsample=.8,colsample_bytree=.8,random_state=42,n_jobs=1,verbose=-1)
    lgbm.fit(xtr,y["train"],sample_weight=w,eval_set=[(xval,y["validation"])],
        callbacks=[lgb.early_stopping(30,verbose=False),lgb.log_evaluation(0)],
        categorical_feature=cats)
    add("LightGBM",lgbm,
        lgbm.predict_proba(xtr)[:,1],lgbm.predict_proba(xval)[:,1],
        lgbm.predict_proba(xhold)[:,1],int(lgbm.best_iteration_ or 350))

    cbtr, cbval = cat_frames(train,val,columns,cats)
    cbhold_source = pd.concat([train,val],ignore_index=True)
    _, cbhold = cat_frames(cbhold_source,test,columns,cats)
    cb = CatBoostClassifier(iterations=350,learning_rate=.04,depth=6,
        loss_function="Logloss",eval_metric="Logloss",random_seed=42,
        thread_count=1,verbose=False,allow_writing_files=False)
    cb.fit(cbtr,y["train"],cat_features=cats,sample_weight=w,
        eval_set=(cbval,y["validation"]),early_stopping_rounds=30,verbose=False)
    add("CatBoost",cb,
        cb.predict_proba(cbtr)[:,1],cb.predict_proba(cbval)[:,1],
        cb.predict_proba(cbhold)[:,1],int(cb.get_best_iteration()+1))

    xgb = XGBClassifier(n_estimators=350,learning_rate=.04,max_depth=6,
        subsample=.8,colsample_bytree=.8,random_state=42,n_jobs=1,
        tree_method="hist",enable_categorical=True,eval_metric="logloss",
        early_stopping_rounds=30)
    xgb.fit(xtr,y["train"],sample_weight=w,eval_set=[(xval,y["validation"])],verbose=False)
    add("XGBoost",xgb,
        xgb.predict_proba(xtr)[:,1],xgb.predict_proba(xval)[:,1],
        xgb.predict_proba(xhold)[:,1],int(xgb.best_iteration+1))

    num=[c for c in columns if c not in cats]
    prep=ColumnTransformer([
        ("cat",OneHotEncoder(handle_unknown="ignore",min_frequency=5),cats),
        ("num",SimpleImputer(strategy="median",add_indicator=True),num)])
    et=Pipeline([("prep",prep),("model",ExtraTreesClassifier(
        n_estimators=400,min_samples_leaf=3,max_features="sqrt",
        random_state=42,n_jobs=1))])
    et.fit(train[columns],y["train"],model__sample_weight=w)
    add("ExtraTrees",et,
        et.predict_proba(train[columns])[:,1],
        et.predict_proba(val[columns])[:,1],
        et.predict_proba(test[columns])[:,1])
    output["models"].sort(key=lambda m:m["holdout"]["log_loss"])
    return output

def main():
    report = {
        "purpose":"Training-set fit, validation generalization, and untouched chronological holdout are measured separately. Holdout is never used for fitting or early stopping.",
        "regular":[evaluate("regular",REGULAR_PATH,s,p) for s,p in
                  (("pre_toss",False),("post_toss",True))],
        "hundred":[evaluate("hundred",HUNDRED_PATH,s,p) for s,p in
                   (("pre_toss",False),("post_toss",True))],
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
