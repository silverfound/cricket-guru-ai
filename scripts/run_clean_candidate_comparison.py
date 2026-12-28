#!/usr/bin/env python3
"""Research-only 3-way feature comparison. Never writes models or production files."""
from __future__ import annotations
import json
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import accuracy_score, log_loss, brier_score_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/model_ready/regular/match_winner_model_ready_v4.csv"
OUT = ROOT / "artifacts/candidates/clean-comparison/metrics.json"
QUARANTINED = {
    "h2h_team1_win_pct_before", "h2h_matches_before",
    "venue_first_innings_avg_before", "venue_second_innings_avg_before",
    "venue_matches_before", "toss_choice_win_pct_before",
}
LEGACY = [
    "format","gender","competition","event_name","team1","team2","venue","source_city",
    "team1_strength_before","team2_strength_before",
    "team1_recent_form_5_before","team2_recent_form_5_before",
    "h2h_team1_win_pct_before","h2h_matches_before",
    "venue_first_innings_avg_before","venue_second_innings_avg_before","venue_matches_before",
    "team1_bat_first_avg_before","team1_bat_second_avg_before",
    "team2_bat_first_avg_before","team2_bat_second_avg_before",
    "team1_bat_first_win_pct_before","team1_bat_second_win_pct_before",
    "team2_bat_first_win_pct_before","team2_bat_second_win_pct_before",
    "team1_venue_win_pct_before","team2_venue_win_pct_before",
    "team1_prior_bowl_matches_before","team1_prior_bowl_wickets_before",
    "team1_prior_team_bowling_avg_before","team1_prior_team_bowling_economy_before",
    "team1_prior_team_bowling_strike_rate_before",
    "team2_prior_bowl_matches_before","team2_prior_bowl_wickets_before",
    "team2_prior_team_bowling_avg_before","team2_prior_team_bowling_economy_before",
    "team2_prior_team_bowling_strike_rate_before","toss_choice_win_pct_before",
]
CAT = {"format","gender","competition","event_name","team1","team2","venue","source_city"}

def _num(v, default=0.0):
    x = pd.to_numeric(pd.Series([v]), errors="coerce").iloc[0]
    return float(x) if pd.notna(x) else float(default)

def build_strict_history(df):
    """Rebuild numerical histories from match outcomes; freeze each calendar date."""
    d = df.copy()
    d["_day"] = pd.to_datetime(d["date"], errors="coerce").dt.normalize()
    d = d[d["_day"].notna()].sort_values(["_day","match_id"], kind="stable")
    elo, ground_elo = defaultdict(lambda:1500.0), defaultdict(lambda:1500.0)
    form, ground_form, h2h = defaultdict(list), defaultdict(list), defaultdict(list)
    seen, ground_seen = defaultdict(int), defaultdict(int)
    batting_rate, batting_wickets = defaultdict(list), defaultdict(list)
    bowling_economy, bowling_wickets = defaultdict(list), defaultdict(list)
    venue_first, venue_second, venue_count = defaultdict(list), defaultdict(list), defaultdict(int)
    records = []
    for day, group in d.groupby("_day", sort=True):
        pending = []
        for _, r in group.iterrows():
            t1, t2 = str(r.team1), str(r.team2)
            fmt, gender = str(r.format), str(r.gender)
            comp = str(r.competition)
            venue = str(r.venue)
            scope = (comp, gender, fmt)
            a, b = (scope,t1), (scope,t2)
            ga, gb = ((scope,venue),t1), ((scope,venue),t2)
            pair = (scope, tuple(sorted((t1,t2))))
            prior = h2h[pair][-10:]
            first = pair[1][0]
            h2h_rate = (sum(x[1] for x in prior)/len(prior)) if prior else 0.5
            if t1 != first: h2h_rate = 1.0-h2h_rate
            f1, f2 = form[a][-5:], form[b][-5:]
            gf1, gf2 = ground_form[ga][-5:], ground_form[gb][-5:]
            perf1_bat, perf2_bat = batting_rate[a][-5:], batting_rate[b][-5:]
            perf1_bowl, perf2_bowl = bowling_economy[a][-5:], bowling_economy[b][-5:]
            first_runs = _num(r.get("first_innings_runs"), np.nan)
            second_runs = _num(r.get("second_innings_runs"), np.nan)
            first_balls = _num(r.get("first_innings_balls"), np.nan)
            second_balls = _num(r.get("second_innings_balls"), np.nan)
            first_wkts = _num(r.get("first_innings_wickets"), np.nan)
            second_wkts = _num(r.get("second_innings_wickets"), np.nan)
            batting_first = str(r.get("batting_first_team",""))
            batting_second = str(r.get("batting_second_team",""))
            if batting_first == t1:
                t1_bat=(first_runs,first_balls,first_wkts); t2_bat=(second_runs,second_balls,second_wkts)
            elif batting_first == t2:
                t2_bat=(first_runs,first_balls,first_wkts); t1_bat=(second_runs,second_balls,second_wkts)
            else:
                t1_bat=(np.nan,np.nan,np.nan); t2_bat=(np.nan,np.nan,np.nan)
            def rate(x): return x[0]/x[1] if np.isfinite(x[0]) and np.isfinite(x[1]) and x[1]>0 else np.nan
            def wkts100(x): return 100*x[2]/x[1] if np.isfinite(x[2]) and np.isfinite(x[1]) and x[1]>0 else np.nan
            def bowl_from_opp(x): return 6*x[0]/x[1] if np.isfinite(x[0]) and np.isfinite(x[1]) and x[1]>0 else np.nan
            # Team 1's bowling figures are derived from team 2's batting innings, and vice versa.
            vfirst = venue_first[scope,venue]
            vsecond = venue_second[scope,venue]
            row = {
                "format":fmt, "gender":gender,
                "team1_elo":elo[a], "team2_elo":elo[b], "elo_diff":elo[a]-elo[b],
                "team1_form5":float(np.mean(f1)) if f1 else .5,
                "team2_form5":float(np.mean(f2)) if f2 else .5,
                "team1_seen":seen[a], "team2_seen":seen[b],
                "team1_ground_elo":ground_elo[ga], "team2_ground_elo":ground_elo[gb],
                "ground_elo_diff":ground_elo[ga]-ground_elo[gb],
                "team1_ground_form5":float(np.mean(gf1)) if gf1 else .5,
                "team2_ground_form5":float(np.mean(gf2)) if gf2 else .5,
                "team1_ground_seen":ground_seen[ga], "team2_ground_seen":ground_seen[gb],
                "h2h_team1_win_rate":h2h_rate, "h2h_matches":len(prior),
                "venue_first_avg":float(np.mean(vfirst)) if vfirst else np.nan,
                "venue_second_avg":float(np.mean(vsecond)) if vsecond else np.nan,
                "venue_prior_matches":venue_count[scope,venue],
                "team1_bat_rate5":float(np.nanmean([x for x in perf1_bat])) if perf1_bat else np.nan,
                "team2_bat_rate5":float(np.nanmean([x for x in perf2_bat])) if perf2_bat else np.nan,
                "team1_bat_wickets100_5":float(np.nanmean(batting_wickets[a][-5:])) if batting_wickets[a] else np.nan,
                "team2_bat_wickets100_5":float(np.nanmean(batting_wickets[b][-5:])) if batting_wickets[b] else np.nan,
                "team1_bowl_economy5":float(np.nanmean(perf1_bowl)) if perf1_bowl else np.nan,
                "team2_bowl_economy5":float(np.nanmean(perf2_bowl)) if perf2_bowl else np.nan,
                "team1_bowl_wickets100_5":float(np.nanmean(bowling_wickets[a][-5:])) if bowling_wickets[a] else np.nan,
                "team2_bowl_wickets100_5":float(np.nanmean(bowling_wickets[b][-5:])) if bowling_wickets[b] else np.nan,
            }
            records.append(row)
            winner = str(r.winner)
            actual = float(winner == t1)
            # Collect current match history updates; apply only after the whole date is scored.
            if winner in (t1,t2):
                bat1_rate, bat2_rate = rate(t1_bat), rate(t2_bat)
                bat1_w, bat2_w = wkts100(t1_bat), wkts100(t2_bat)
                bowl1_e, bowl2_e = bowl_from_opp(t2_bat), bowl_from_opp(t1_bat)
                bowl1_w, bowl2_w = wkts100(t2_bat), wkts100(t1_bat)
                pending.append((a,b,ga,gb,pair,actual,t1, t2, winner,
                                bat1_rate,bat2_rate,bat1_w,bat2_w,
                                bowl1_e,bowl2_e,bowl1_w,bowl2_w,
                                first_runs,second_runs,venue))
        for item in pending:
            (a,b,ga,gb,pair,actual,t1,t2,winner,br1,br2,bw1,bw2,be1,be2,bo1,bo2,fr,sr,venue)=item
            expected=1/(1+10**((elo[b]-elo[a])/400)); delta=24*(actual-expected)
            elo[a]+=delta; elo[b]-=delta
            expected_g=1/(1+10**((ground_elo[gb]-ground_elo[ga])/400)); dg=20*(actual-expected_g)
            ground_elo[ga]+=dg; ground_elo[gb]-=dg
            form[a].append(actual); form[b].append(1-actual)
            ground_form[ga].append(actual); ground_form[gb].append(1-actual)
            seen[a]+=1; seen[b]+=1; ground_seen[ga]+=1; ground_seen[gb]+=1
            h2h[pair].append((t1, actual if t1==pair[1][0] else 1-actual))
            batting_rate[a].append(br1); batting_rate[b].append(br2)
            batting_wickets[a].append(bw1); batting_wickets[b].append(bw2)
            bowling_economy[a].append(be1); bowling_economy[b].append(be2)
            bowling_wickets[a].append(bo1); bowling_wickets[b].append(bo2)
            if np.isfinite(fr): venue_first[a[0],venue].append(fr)
            if np.isfinite(sr): venue_second[a[0],venue].append(sr)
            venue_count[a[0],venue]+=1
    hist = pd.DataFrame(records, index=d.index)
    hist = hist.reindex(df.index)
    hist.index = df.index
    out = pd.concat([df.reset_index(drop=True), hist.reset_index(drop=True)], axis=1)
    return out

def ece(y,p,bins=10):
    edges=np.linspace(0,1,bins+1); total=0.0
    for i in range(bins):
        m=(p>=edges[i]) & ((p<edges[i+1]) if i<bins-1 else (p<=edges[i+1]))
        if m.any(): total += float(m.mean())*abs(float(p[m].mean())-float(y[m].mean()))
    return total

def metric(y,p):
    p=np.clip(np.asarray(p),1e-7,1-1e-7); y=np.asarray(y,dtype=int)
    return {"Accuracy":float(accuracy_score(y,p>=.5)),
            "Log Loss":float(log_loss(y,p,labels=[0,1])),
            "Brier":float(brier_score_loss(y,p)),
            "AUC":float(roc_auc_score(y,p)) if len(np.unique(y))==2 else None,
            "ECE":float(ece(y,p))}

def prepare(train, other, cols):
    a=train[cols].copy(); b=other[cols].copy()
    cats=[c for c in cols if c in CAT]
    for c in cats:
        vocab=pd.Index(a[c].dropna().astype(str).unique())
        a[c]=pd.Categorical(a[c].astype("string"),categories=vocab)
        b[c]=pd.Categorical(b[c].astype("string"),categories=vocab)
    for c in cols:
        if c not in cats:
            a[c]=pd.to_numeric(a[c],errors="coerce")
            b[c]=pd.to_numeric(b[c],errors="coerce")
    return a,b,cats

def date_folds(df):
    dates=np.array(sorted(df["_date"].dropna().dt.normalize().unique()))
    for fold,(tr,va,te) in enumerate(((.55,.70,.80),(.65,.80,.90),(.75,.90,1.0)),1):
        a,b,c=[min(len(dates),int(np.floor(len(dates)*x))) for x in (tr,va,te)]
        td,vd,ed=dates[:a],dates[a:b],dates[b:c]
        train=df[df["_date"].dt.normalize().isin(td)].copy()
        val=df[df["_date"].dt.normalize().isin(vd)].copy()
        test=df[df["_date"].dt.normalize().isin(ed)].copy()
        if train.empty or val.empty or test.empty: raise ValueError("Empty chronological fold")
        yield fold,train,val,test

def main():
    df=pd.read_csv(DATA,low_memory=False)
    df["target_team1_won"]=(df["winner"].astype(str)==df["team1"].astype(str)).astype(int)
    df["_date"]=pd.to_datetime(df["date"],errors="coerce")
    df=df[df["_date"].notna() & df["winner"].notna()].copy().reset_index(drop=True)
    if df["target_team1_won"].nunique()!=2: raise ValueError("Target must contain both classes")
    history=build_strict_history(df)
    # Historical baseline reproduces the current candidate's full v4 PRE_TOSS feature list.
    baseline=[c for c in LEGACY if c in df.columns]
    if len(baseline)<20: raise ValueError(f"Unexpected baseline feature coverage: {len(baseline)}")
    drop_toss=[c for c in baseline if c!="toss_choice_win_pct_before"]
    hist_cols=[c for c in history.columns if c in {
        "format","gender","team1_elo","team2_elo","elo_diff","team1_form5","team2_form5",
        "team1_seen","team2_seen","team1_ground_elo","team2_ground_elo","ground_elo_diff",
        "team1_ground_form5","team2_ground_form5","team1_ground_seen","team2_ground_seen",
        "h2h_team1_win_rate","h2h_matches","venue_first_avg","venue_second_avg","venue_prior_matches",
        "team1_bat_rate5","team2_bat_rate5","team1_bat_wickets100_5","team2_bat_wickets100_5",
        "team1_bowl_economy5","team2_bowl_economy5","team1_bowl_wickets100_5","team2_bowl_wickets100_5"}]
    variants={"Baseline (current v4 candidate)":(df,baseline),
              "Quarantined (drop toss_choice)":(df,drop_toss),
              "History-only (strict prior-date)":(history,hist_cols)}
    results=[]
    for fold,train0,val0,test0 in date_folds(df):
        for name,(source,cols) in variants.items():
            train=source.loc[train0.index]; val=source.loc[val0.index]; test=source.loc[test0.index]
            cats=[c for c in cols if c in CAT]
            xtr,xv,cats=prepare(train,val,cols); _,xt,_=prepare(train,test,cols)
            ytr=train.target_team1_won.to_numpy(); yv=val.target_team1_won.to_numpy(); yt=test.target_team1_won.to_numpy()
            model=lgb.LGBMClassifier(n_estimators=350,learning_rate=.04,max_depth=6,num_leaves=31,
                subsample=.8,colsample_bytree=.8,random_state=42,n_jobs=1,verbose=-1)
            years=train["_date"].dt.year
            weights=np.select([years>=2023,years>=2020],[3.5,2.0],default=1.0)
            model.fit(xtr,ytr,sample_weight=weights,eval_set=[(xv,yv)],
                callbacks=[lgb.early_stopping(30,verbose=False),lgb.log_evaluation(0)],
                categorical_feature=cats)
            ptrain=model.predict_proba(xtr)[:,1]; ptest=model.predict_proba(xt)[:,1]
            mt=metric(yt,ptest); train_acc=float(accuracy_score(ytr,ptrain>=.5))
            mt["Train-to-Test gap (pp)"]=abs(train_acc-mt["Accuracy"])*100
            results.append({"fold":fold,"comparison":name,"features":len(cols),
                            "train_rows":len(train),"validation_rows":len(val),"test_rows":len(test),
                            "metrics":mt})
    metric_names=["Accuracy","Log Loss","Brier","AUC","ECE","Train-to-Test gap (pp)"]
    summary=[]
    for name in variants:
        rows=[r for r in results if r["comparison"]==name]
        summary.append({"comparison":name,"features":rows[0]["features"],
                        "metrics":{k:float(np.mean([r["metrics"][k] for r in rows])) for k in metric_names}})
    report={"purpose":"Research-only chronological comparison; baseline rows are legacy reference only.",
            "source_csv_sha256_expected":"67807ac44750167258340cc36030a1d8d5aff47d",
            "folds":3,"same_day_cutoff":"all features frozen before any match from that date updates history",
            "quarantined_columns":sorted(QUARANTINED),
            "history_only_excludes_raw_labels":["team1","team2","venue","event_name","source_city","competition"],
            "summary":summary,"fold_results":results}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(report,indent=2))
    print(json.dumps({"summary":summary,"folds":3,"quarantined_columns":sorted(QUARANTINED)},indent=2))
if __name__=="__main__": main()
