#!/usr/bin/env python3
"""Fair chronological benchmark of LightGBM, CatBoost, XGBoost and ExtraTrees."""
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

OUT = Path("artifacts/candidates/model-benchmark/model_benchmark.json")

def metrics(y, p):
    p = np.clip(np.asarray(p, dtype=float), 1e-7, 1-1e-7)
    return {
        "accuracy": float(accuracy_score(y, p >= .5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else None,
    }

def catboost_frames(train, other, columns, cat_cols):
    a, b = train[columns].copy(), other[columns].copy()
    for c in cat_cols:
        a[c] = a[c].astype("string").fillna("__MISSING__").astype(str)
        b[c] = b[c].astype("string").fillna("__MISSING__").astype(str)
    for c in columns:
        if c not in cat_cols:
            a[c] = pd.to_numeric(a[c], errors="coerce")
            b[c] = pd.to_numeric(b[c], errors="coerce")
    return a, b

def run_one(label, path, stage, post):
    import lightgbm as lgb
    from catboost import CatBoostClassifier
    from xgboost import XGBClassifier

    df = load_and_validate(path, label)
    train, val, test, _, _ = chronological_train_validation_test_split(df)
    columns = feature_columns(df, post)
    cat_cols = [c for c in columns if c in CATEGORICAL_FEATURES]
    x_train, x_val, _ = prepare_matrix(train, val, columns)
    x_test = prepare_holdout_matrix(pd.concat([train, val]), test, columns)
    y_train = train["target_team1_won"].to_numpy()
    y_val = val["target_team1_won"].to_numpy()
    y_test = test["target_team1_won"].to_numpy()
    w_train = recency_weight(train["_parsed_date"])

    results = []
    # LightGBM: existing algorithm/settings retained as a benchmark control.
    lgbm = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=.04, max_depth=6, num_leaves=31,
        subsample=.8, colsample_bytree=.8, random_state=42, n_jobs=1, verbose=-1,
    )
    lgbm.fit(x_train, y_train, sample_weight=w_train, eval_set=[(x_val, y_val)],
             callbacks=[lgb.early_stopping(30, verbose=False), lgb.log_evaluation(0)],
             categorical_feature=cat_cols)
    results.append({"model":"LightGBM","best_iteration":int(lgbm.best_iteration_ or 350),
                    "metrics":metrics(y_test,lgbm.predict_proba(x_test)[:,1])})

    # CatBoost: native categorical handling, same chronological partitions and weights.
    cb_train, cb_val = catboost_frames(train, val, columns, cat_cols)
    _, cb_test = catboost_frames(pd.concat([train,val]), test, columns, cat_cols)
    cb = CatBoostClassifier(iterations=350, learning_rate=.04, depth=6,
        loss_function="Logloss", eval_metric="Logloss", random_seed=42,
        thread_count=1, verbose=False, allow_writing_files=False)
    cb.fit(cb_train, y_train, cat_features=cat_cols, sample_weight=w_train,
           eval_set=(cb_val,y_val), early_stopping_rounds=30, verbose=False)
    results.append({"model":"CatBoost","best_iteration":int(cb.get_best_iteration()+1),
                    "metrics":metrics(y_test,cb.predict_proba(cb_test)[:,1])})

    # XGBoost: native categorical support; unseen categories stay missing.
    xgb = XGBClassifier(n_estimators=350, learning_rate=.04, max_depth=6,
        subsample=.8, colsample_bytree=.8, random_state=42, n_jobs=1,
        tree_method="hist", enable_categorical=True, eval_metric="logloss",
        early_stopping_rounds=30)
    xgb.fit(x_train, y_train, sample_weight=w_train, eval_set=[(x_val,y_val)], verbose=False)
    results.append({"model":"XGBoost","best_iteration":int(xgb.best_iteration+1),
                    "metrics":metrics(y_test,xgb.predict_proba(x_test)[:,1])})

    # ExtraTrees: one-hot categoricals and native median imputation for numeric fields.
    num_cols=[c for c in columns if c not in cat_cols]
    prep=ColumnTransformer([
        ("cat",OneHotEncoder(handle_unknown="ignore",min_frequency=5),cat_cols),
        ("num",SimpleImputer(strategy="median",add_indicator=True),num_cols),
    ])
    et=Pipeline([("prep",prep),("model",ExtraTreesClassifier(
        n_estimators=400,min_samples_leaf=3,max_features="sqrt",
        class_weight=None,random_state=42,n_jobs=1))])
    et.fit(train[columns],y_train,model__sample_weight=w_train)
    results.append({"model":"ExtraTrees","best_iteration":None,
                    "metrics":metrics(y_test,et.predict_proba(test[columns])[:,1])})

    prevalence=float(pd.concat([train["target_team1_won"],val["target_team1_won"]]).mean())
    baseline=metrics(y_test,np.full(len(y_test),prevalence))
    results.sort(key=lambda r:r["metrics"]["log_loss"])
    return {
        "dataset":label,"stage":stage,"features":len(columns),
        "train_rows":len(train),"validation_rows":len(val),"test_rows":len(test),
        "test_first_date":str(test["_parsed_date"].min().date()),
        "test_last_date":str(test["_parsed_date"].max().date()),
        "baseline":baseline,"models_ranked_by_log_loss":results,
    }

def main():
    report={"method":"One fixed chronological train/validation/test split per dataset; validation for early stopping only; final test evaluated once. Same audited feature lists and recency weights; no production files changed.",
      "regular":[run_one("regular",REGULAR_PATH,s,p) for s,p in (("pre_toss",False),("post_toss",True))],
      "hundred":[run_one("hundred",HUNDRED_PATH,s,p) for s,p in (("pre_toss",False),("post_toss",True))]}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
