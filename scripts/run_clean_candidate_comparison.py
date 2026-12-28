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
    """Rebuild code-derived team/venue/Elo history; freeze each calendar date."""
    d = df.copy()
    d["_day"] = pd.to_datetime(d["date"], errors="coerce").dt.normalize()
    d = d[d["_day"].notna()].sort_values(["_day","match_id"], kind="stable")
    all_matches, all_wins = defaultdict(int), defaultdict(int)
    fmt_matches, fmt_wins = defaultdict(int), defaultdict(int)
    venue_scores, venue_total = defaultdict(list), defaultdict(int)
    venue_chase, venue_fmt_scores = defaultdict(int), defaultdict(list)
    venue_fmt_total, venue_fmt_chase = defaultdict(int), defaultdict(int)
    team_venue_matches, team_venue_wins = defaultdict(int), defaultdict(int)
    team_recent, h2h = defaultdict(list), defaultdict(list)
    elo, ground_elo = defaultdict(lambda:1500.0), defaultdict(lambda:1500.0)
    comp_form, ground_form, comp_h2h = defaultdict(list), defaultdict(list), defaultdict(list)
    comp_seen, ground_seen = defaultdict(int), defaultdict(int)
    records = []
    for day, group in d.groupby("_day", sort=True):
        pending = []
        for _, r in group.iterrows():
            t1, t2 = str(r.team1), str(r.team2)
            fmt, gender = str(r.format), str(r.gender)
            comp, venue = str(r.competition), str(r.venue)
            scope = (comp, gender, fmt)
            a, b = (scope,t1), (scope,t2)
            ga, gb = ((scope,venue),t1), ((scope,venue),t2)
            pair = tuple(sorted((t1,t2)))
            h2h_prior = h2h[(gender,pair)][-10:]
            h2h_rate = sum(x == t1 for x in h2h_prior)/len(h2h_prior) if h2h_prior else .5
            f1, f2 = team_recent[(gender,t1)][-5:], team_recent[(gender,t2)][-5:]
            cf1, cf2 = comp_form[a][-5:], comp_form[b][-5:]
            gf1, gf2 = ground_form[ga][-5:], ground_form[gb][-5:]
            comp_pair = (scope,pair)
            prior_comp_h2h = comp_h2h[comp_pair][-10:]
            first = pair[0]
            comp_rate = sum(x[1] for x in prior_comp_h2h)/len(prior_comp_h2h) if prior_comp_h2h else .5
            if t1 != first: comp_rate = 1.0-comp_rate

            overall1 = all_wins[gender,t1]/all_matches[gender,t1] if all_matches[gender,t1] >= 3 else .5
            overall2 = all_wins[gender,t2]/all_matches[gender,t2] if all_matches[gender,t2] >= 3 else .5
            strength1 = fmt_wins[gender,fmt,t1]/fmt_matches[gender,fmt,t1] if fmt_matches[gender,fmt,t1] >= 5 else overall1
            strength2 = fmt_wins[gender,fmt,t2]/fmt_matches[gender,fmt,t2] if fmt_matches[gender,fmt,t2] >= 5 else overall2
            tv1m, tv2m = team_venue_matches[gender,t1,venue], team_venue_matches[gender,t2,venue]
            tv1 = team_venue_wins[gender,t1,venue]/tv1m if tv1m >= 2 else .5
            tv2 = team_venue_wins[gender,t2,venue]/tv2m if tv2m >= 2 else .5

            fkey=(gender,fmt,venue); vkey=(gender,venue)
            f_scores=venue_fmt_scores[fkey]; f_total=venue_fmt_total[fkey]
            if f_scores and f_total >= 10:
                venue_avg=float(np.mean(f_scores))
                chase_pct=100.0*venue_fmt_chase[fkey]/f_total
            else:
                scores=venue_scores[vkey]
                venue_avg=float(np.mean(scores)) if scores else 160.0
                chase_pct=100.0*venue_chase[vkey]/venue_total[vkey] if venue_total[vkey] else 50.0

            first_team=str(r.get("batting_first_team",""))
            first_runs=_num(r.get("first_innings_runs"),np.nan)
            second_runs=_num(r.get("second_innings_runs"),np.nan)
            if first_team == t1:
                team1_runs,team2_runs=first_runs,second_runs
            elif first_team == t2:
                team1_runs,team2_runs=second_runs,first_runs
            else:
                team1_runs,team2_runs=np.nan,np.nan

            records.append({
                "team1_strength":strength1,"team2_strength":strength2,"strength_diff":strength1-strength2,
                "venue_avg_score":venue_avg,"venue_chase_bias":chase_pct,
                "team1_venue_win_pct":tv1,"team2_venue_win_pct":tv2,
                "h2h_team1_win_pct":h2h_rate,
                "form_team1":float(np.mean(f1)) if f1 else .5,
                "form_team2":float(np.mean(f2)) if f2 else .5,
                "team1_elo":elo[a],"team2_elo":elo[b],"elo_diff":elo[a]-elo[b],
                "team1_form5":float(np.mean(cf1)) if cf1 else .5,
                "team2_form5":float(np.mean(cf2)) if cf2 else .5,
                "team1_seen":comp_seen[a],"team2_seen":comp_seen[b],
                "team1_ground_elo":ground_elo[ga],"team2_ground_elo":ground_elo[gb],
                "ground_elo_diff":ground_elo[ga]-ground_elo[gb],
                "team1_ground_form5":float(np.mean(gf1)) if gf1 else .5,
                "team2_ground_form5":float(np.mean(gf2)) if gf2 else .5,
                "team1_ground_seen":ground_seen[ga],"team2_ground_seen":ground_seen[gb],
                "h2h_team1_win_rate":comp_rate,"h2h_matches":len(prior_comp_h2h),
            })
            winner=str(r.winner)
            if winner not in (t1,t2): continue
            actual=float(winner==t1)
            toss_decision=str(r.get("toss_decision","")).lower()
            pending.append((t1,t2,fmt,gender,comp,venue,winner,actual,
                            team1_runs,team2_runs,toss_decision,a,b,ga,gb,pair,first))
        # No result from this date enters any feature calculated for this same date.
        for item in pending:
            (t1,t2,fmt,gender,comp,venue,winner,actual,r1,r2,toss_decision,
             a,b,ga,gb,pair,first)=item
            for team in (t1,t2):
                all_matches[gender,team]+=1
                fmt_matches[gender,fmt,team]+=1
            all_wins[gender,winner]+=1
            fmt_wins[gender,fmt,winner]+=1
            if np.isfinite(r1): venue_scores[gender,venue].append(r1)
            if np.isfinite(r2): venue_scores[gender,venue].append(r2)
            venue_total[gender,venue]+=1
            if toss_decision=="bowl" and winner==t2:
                venue_chase[gender,venue]+=1
            if np.isfinite(r1): venue_fmt_scores[gender,fmt,venue].append(r1)
            if np.isfinite(r2): venue_fmt_scores[gender,fmt,venue].append(r2)
            venue_fmt_total[gender,fmt,venue]+=1
            if toss_decision=="bowl" and winner==t2:
                venue_fmt_chase[gender,fmt,venue]+=1
            for team in (t1,t2): team_venue_matches[gender,team,venue]+=1
            team_venue_wins[gender,winner,venue]+=1
            h2h[gender,pair].append(winner)
            team_recent[gender,t1].append(actual)
            team_recent[gender,t2].append(1.0-actual)

            expected=1/(1+10**((elo[b]-elo[a])/400)); delta=24*(actual-expected)
            elo[a]+=delta; elo[b]-=delta
            expected_g=1/(1+10**((ground_elo[gb]-ground_elo[ga])/400)); dg=20*(actual-expected_g)
            ground_elo[ga]+=dg; ground_elo[gb]-=dg
            comp_form[a].append(actual); comp_form[b].append(1.0-actual)
            ground_form[ga].append(actual); ground_form[gb].append(1.0-actual)
            comp_seen[a]+=1; comp_seen[b]+=1; ground_seen[ga]+=1; ground_seen[gb]+=1
            comp_h2h[(a[0],pair)].append((first,actual if t1==first else 1.0-actual))
    hist = pd.DataFrame(records, index=d.index).reindex(df.index)
    return pd.concat([df.reset_index(drop=True),hist.reset_index(drop=True)],axis=1)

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
        "format","gender","team1_strength","team2_strength","strength_diff",
        "venue_avg_score","venue_chase_bias","team1_venue_win_pct","team2_venue_win_pct",
        "h2h_team1_win_pct","form_team1","form_team2",
        "team1_elo","team2_elo","elo_diff","team1_form5","team2_form5",
        "team1_seen","team2_seen","team1_ground_elo","team2_ground_elo","ground_elo_diff",
        "team1_ground_form5","team2_ground_form5","team1_ground_seen","team2_ground_seen",
        "h2h_team1_win_rate","h2h_matches"}]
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
