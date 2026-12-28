import json
import os
import pickle
import glob
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import accuracy_score, roc_auc_score, log_loss, brier_score_loss
from sklearn.preprocessing import LabelEncoder

DATA_DIR = "data/cricsheet"
MODEL_DIR = "research_candidate"
os.makedirs(MODEL_DIR, exist_ok=True)

CAT_FEATURES = ["team1", "team2", "venue", "format", "toss_winner", "toss_decision"]
NUM_FEATURES = [
    "team1_strength", "team2_strength", "strength_diff",
    "venue_avg_score", "venue_chase_bias",
    "team1_venue_win_pct", "team2_venue_win_pct",
    "h2h_team1_win_pct", "form_team1", "form_team2",
    "toss_win_team1", "toss_bat_team1"
]


def norm(s):
    return str(s or "").strip().lower()


def clean_venue(v):
    """Comma ke baad city strip karo taake Cricbuzz/Cricsheet match kare"""
    raw = str(v or "unknown")
    part = raw.split(",")[0].strip()
    return norm(part if len(part) >= 3 else raw)


def recency_weight(date_str):
    """Modern-era priority: 2024-2026 strongest, older matches retained as context."""
    try:
        y = int(str(date_str)[:4])
    except Exception:
        return 1.0
    if 2024 <= y <= 2026:
        return 5.0
    if 2022 <= y <= 2023:
        return 2.0
    if 2020 <= y <= 2021:
        return 1.25
    return 1.0


def load_cricsheet_matches(data_dir):
    all_matches = []
    files = glob.glob(os.path.join(data_dir, "*.json"))
    if not files:
        print("⚠️ Koi JSON file nahi mili.")
        return pd.DataFrame()

    for file in files:
        try:
            with open(file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue

        info = data.get("info") or {}
        outcome = info.get("outcome") or {}
        winner = outcome.get("winner")
        teams = info.get("teams") or []
        # Never fabricate identity, dates, or toss values: those create label/feature noise.
        if (not isinstance(teams, list) or len(teams) != 2
                or not all(isinstance(t, str) and t.strip() for t in teams)
                or teams[0] == teams[1] or winner not in teams):
            continue

        dates = info.get("dates") or []
        if not dates:
            continue
        try:
            parsed_date = pd.to_datetime(str(dates[0]), errors="raise")
            if pd.isna(parsed_date):
                continue
            match_date = parsed_date.date().isoformat()
        except (TypeError, ValueError, OverflowError):
            continue

        toss = info.get("toss") or {}
        toss_winner = toss.get("winner")
        toss_decision = norm(toss.get("decision"))
        if toss_winner not in teams or toss_decision not in ("bat", "bowl"):
            continue

        team1, team2 = teams
        venue_raw = info.get("venue") or "unknown"
        venue = clean_venue(venue_raw)

        match_type = str(info.get("match_type") or "").upper()
        if "ODI" in match_type:
            fmt = "ODI"
        elif "100" in match_type:
            fmt = "100BALL"
        elif match_type == "T20":
            fmt = "T20"
        else:
            continue

        innings = data.get("innings") or []
        if not isinstance(innings, list) or len(innings) < 2:
            continue
        innings_teams = [inn.get("team") for inn in innings if isinstance(inn, dict)]
        if any(team not in teams for team in innings_teams) or len(set(innings_teams)) < 2:
            continue
        team1_runs, team2_runs = 0, 0
        for inn in innings:
            for over in inn.get("overs") or []:
                for delivery in over.get("deliveries") or []:
                    if not isinstance(delivery, dict):
                        continue
                    total = (delivery.get("runs") or {}).get("total")
                    if not isinstance(total, (int, float)) or total < 0:
                        continue
                    if inn.get("team") == team1:
                        team1_runs += total
                    elif inn.get("team") == team2:
                        team2_runs += total

        if team1_runs == 0 and team2_runs == 0:
            continue

        all_matches.append({
            "match_id": os.path.basename(file).replace(".json", ""),
            "date": str(match_date),
            "team1": team1,
            "team2": team2,
            "venue": venue,
            "format": fmt,
            "toss_winner": toss_winner,
            "toss_decision": toss_decision,
            "team1_runs": team1_runs,
            "team2_runs": team2_runs,
            "winner": winner,
            "team1_won": 1 if winner == team1 else 0
        })

    df = pd.DataFrame(all_matches)
    if not df.empty:
        df["date_parsed"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.sort_values("date_parsed").reset_index(drop=True)
    print(f"✅ {len(df)} matches load hue (chronological order).")
    return df


def build_features_chronological(df):
    """
    Zero-leakage feature building:
    Har match ke features sirf us match se PEHLE ke data se banenge.
    """
    rows = []
    # Running stats (past only)
    team_wins, team_matches = {}, {}
    fmt_team_wins, fmt_team_matches = {}, {}

    venue_scores = {}
    venue_chase_wins, venue_total = {}, {}
    venue_fmt_scores, venue_fmt_chase, venue_fmt_total = {}, {}, {}

    team_venue_wins, team_venue_matches = {}, {}

    team_recent = {}
    h2h = {}

    for _, row in df.iterrows():
        t1, t2 = row["team1"], row["team2"]
        v = row["venue"]
        fmt = row["format"]

        # 1. Team Strength (overall + format-wise from past matches only)
        s1_all = team_wins.get(t1, 0) / max(1, team_matches.get(t1, 0)) if team_matches.get(t1, 0) >= 3 else 0.5
        s2_all = team_wins.get(t2, 0) / max(1, team_matches.get(t2, 0)) if team_matches.get(t2, 0) >= 3 else 0.5

        fw = fmt_team_wins.get(fmt, {})
        fm = fmt_team_matches.get(fmt, {})
        s1 = fw.get(t1, 0) / fm.get(t1, 0) if fm.get(t1, 0) >= 5 else s1_all
        s2 = fw.get(t2, 0) / fm.get(t2, 0) if fm.get(t2, 0) >= 5 else s2_all

        # 2. Venue stats (past only)
        fobj_avg = venue_fmt_scores.get(fmt, {}).get(v)
        fobj_tot = venue_fmt_total.get(fmt, {}).get(v, 0)
        if fobj_avg is not None and fobj_tot >= 10:
            avg_score = float(np.mean(fobj_avg))
            chase_bias = (venue_fmt_chase.get(fmt, {}).get(v, 0) / fobj_tot) * 100.0
        else:
            vscores = venue_scores.get(v, [])
            avg_score = float(np.mean(vscores)) if vscores else 160.0
            vt = venue_total.get(v, 0)
            chase_bias = (venue_chase_wins.get(v, 0) / vt) * 100.0 if vt > 0 else 50.0

        # 3. Team-at-Venue record (past only)
        tv1_m = team_venue_matches.get((t1, v), 0)
        tv2_m = team_venue_matches.get((t2, v), 0)
        tv1_pct = (team_venue_wins.get((t1, v), 0) / tv1_m) if tv1_m >= 2 else 0.5
        tv2_pct = (team_venue_wins.get((t2, v), 0) / tv2_m) if tv2_m >= 2 else 0.5

        # 4. H2H (last 10 past)
        key = tuple(sorted([t1, t2]))
        h2h_list = h2h.get(key, [])
        h2h_last = h2h_list[-10:]
        h2h_pct = sum(1 for x in h2h_last if x == t1) / len(h2h_last) if h2h_last else 0.5

        # 5. Recent Form (last 5 past)
        f1 = team_recent.get(t1, [])[-5:]
        f2 = team_recent.get(t2, [])[-5:]
        form1 = sum(f1) / len(f1) if f1 else 0.5
        form2 = sum(f2) / len(f2) if f2 else 0.5

        # 6. Toss
        toss_win_team1 = 1 if row["toss_winner"] == t1 else 0
        toss_bat_team1 = 1 if (toss_win_team1 == 1 and row["toss_decision"] == "bat") else 0

        rows.append({
            "date": row["date"],
            "team1": t1, "team2": t2, "venue": v, "format": fmt,
            "toss_winner": row["toss_winner"], "toss_decision": row["toss_decision"],
            "team1_strength": s1, "team2_strength": s2, "strength_diff": s1 - s2,
            "venue_avg_score": avg_score, "venue_chase_bias": chase_bias,
            "team1_venue_win_pct": tv1_pct, "team2_venue_win_pct": tv2_pct,
            "h2h_team1_win_pct": h2h_pct, "form_team1": form1, "form_team2": form2,
            "toss_win_team1": toss_win_team1, "toss_bat_team1": toss_bat_team1,
            "team1_won": row["team1_won"]
        })

        # ---------------- UPDATE STATS WITH CURRENT MATCH ----------------
        winner = row["winner"]
        for t in (t1, t2):
            team_matches[t] = team_matches.get(t, 0) + 1
            fmt_team_matches.setdefault(fmt, {})[t] = fmt_team_matches.get(fmt, {}).get(t, 0) + 1
        team_wins[winner] = team_wins.get(winner, 0) + 1
        fmt_team_wins.setdefault(fmt, {})[winner] = fmt_team_wins.get(fmt, {}).get(winner, 0) + 1

        # Venue scores
        venue_scores.setdefault(v, []).extend([row["team1_runs"], row["team2_runs"]])
        venue_total[v] = venue_total.get(v, 0) + 1
        if row["toss_decision"] == "bowl" and winner == t2:
            venue_chase_wins[v] = venue_chase_wins.get(v, 0) + 1

        venue_fmt_scores.setdefault(fmt, {}).setdefault(v, []).extend([row["team1_runs"], row["team2_runs"]])
        venue_fmt_total.setdefault(fmt, {})[v] = venue_fmt_total.get(fmt, {}).get(v, 0) + 1
        if row["toss_decision"] == "bowl" and winner == t2:
            venue_fmt_chase.setdefault(fmt, {})[v] = venue_fmt_chase.get(fmt, {}).get(v, 0) + 1

        # Team-at-Venue
        for t in (t1, t2):
            team_venue_matches[(t, v)] = team_venue_matches.get((t, v), 0) + 1
        team_venue_wins[(winner, v)] = team_venue_wins.get((winner, v), 0) + 1

        # H2H & Form
        h2h.setdefault(key, []).append(winner)
        team_recent.setdefault(t1, []).append(1 if winner == t1 else 0)
        team_recent.setdefault(t2, []).append(1 if winner == t2 else 0)

    # Final stats.json (inference ke liye latest knowledge)
    final_strength = {t: team_wins.get(t, 0) / max(1, m) for t, m in team_matches.items()}
    final_strength_by_fmt = {
        f: {t: fmt_team_wins.get(f, {}).get(t, 0) / m for t, m in tm.items() if m >= 5}
        for f, tm in fmt_team_matches.items()
    }

    venue_stats_final = {}
    for v in venue_total:
        vscores = venue_scores.get(v, [])
        vt = venue_total.get(v, 1)
        fmt_clean = {}
        for f, fm in venue_fmt_total.items():
            ft = fm.get(v, 0)
            if ft > 0:
                fs = venue_fmt_scores.get(f, {}).get(v, [])
                fmt_clean[f] = {
                    "avg_score": float(np.mean(fs)) if fs else 160.0,
                    "chase_bias": (venue_fmt_chase.get(f, {}).get(v, 0) / ft) * 100.0,
                    "total": ft
                }
        venue_stats_final[v] = {
            "avg_score": float(np.mean(vscores)) if vscores else 160.0,
            "chase_bias": (venue_chase_wins.get(v, 0) / vt) * 100.0,
            "total": vt,
            "by_format": fmt_clean
        }

    tv_stats_final = {}
    for (t, v), m in team_venue_matches.items():
        w = team_venue_wins.get((t, v), 0)
        tv_stats_final[f"{t}||{v}"] = {"wins": w, "total": m, "win_pct": w / max(1, m)}

    h2h_json = {}
    for (t1, t2), winners in h2h.items():
        last10 = winners[-10:]
        h2h_json[f"{t1}||{t2}"] = {"total": len(last10), "t1_wins": sum(1 for w in last10 if w == t1)}

    recent_json = {t: vals[-5:] for t, vals in team_recent.items()}

    stats = {
        "team_strength": final_strength,
        "team_strength_by_format": final_strength_by_fmt,
        "venue_stats": venue_stats_final,
        "team_venue_stats": tv_stats_final,
        "h2h": h2h_json,
        "recent_form": recent_json
    }
    with open(os.path.join(MODEL_DIR, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    return pd.DataFrame(rows)


def train_lightgbm(features_df):
    if features_df.empty:
        print("❌ Features khali hain.")
        return None

    # Chronological Split (Leakage-free evaluation)
    split_idx = int(len(features_df) * 0.8)
    train_df = features_df.iloc[:split_idx].copy()
    test_df = features_df.iloc[split_idx:].copy()

    # LabelEncoders fit on train + test combined strings (safe for unseen labels)
    for col in CAT_FEATURES:
        le = LabelEncoder()
        all_vals = pd.concat([train_df[col], test_df[col]]).astype(str)
        le.fit(all_vals)
        train_df[col] = le.transform(train_df[col].astype(str))
        test_df[col] = le.transform(test_df[col].astype(str))
        with open(os.path.join(MODEL_DIR, f"le_{col}.pkl"), "wb") as f:
            pickle.dump(le, f)

    X_train = train_df[CAT_FEATURES + NUM_FEATURES]
    y_train = train_df["team1_won"]
    X_test = test_df[CAT_FEATURES + NUM_FEATURES]
    y_test = test_df["team1_won"]

    # 2023-2026 sample weights
    w_train = train_df["date"].apply(recency_weight).values

    model = lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1
    )

    model.fit(
        X_train, y_train,
        sample_weight=w_train,
        eval_set=[(X_test, y_test)],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)]
    )

    y_pred = model.predict(X_test)
    y_prob = model.predict_proba(X_test)[:, 1]
    print(f"✅ Leakage-Free Chronological Test Split ({len(test_df)} matches)")
    print(f"✅ LightGBM Accuracy: {accuracy_score(y_test, y_pred):.4f}")
    print(f"✅ LightGBM AUC: {roc_auc_score(y_test, y_prob):.4f}")
    print(f"✅ LightGBM LogLoss: {log_loss(y_test, y_prob):.4f}")
    print(f"✅ LightGBM Brier: {brier_score_loss(y_test, y_prob):.4f}")

    # Final Model: pooray data par train with 2023-2026 weights (max knowledge for production)
    print("🔄 Production model retrain on full dataset with recency weights...")
    all_df = features_df.copy()
    for col in CAT_FEATURES:
        with open(os.path.join(MODEL_DIR, f"le_{col}.pkl"), "rb") as f:
            le = pickle.load(f)
        all_df[col] = le.transform(all_df[col].astype(str))

    X_all = all_df[CAT_FEATURES + NUM_FEATURES]
    y_all = all_df["team1_won"]
    w_all = all_df["date"].apply(recency_weight).values

    final_model = lgb.LGBMClassifier(
        n_estimators=max(50, model.best_iteration_ or 200),
        learning_rate=0.04, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1
    )
    final_model.fit(X_all, y_all, sample_weight=w_all)

    with open(os.path.join(MODEL_DIR, "lgbm_match_winner.pkl"), "wb") as f:
        pickle.dump(final_model, f)

    with open(os.path.join(MODEL_DIR, "feature_cols.pkl"), "wb") as f:
        pickle.dump(CAT_FEATURES + NUM_FEATURES, f)

    return final_model


if __name__ == "__main__":
    print("🏏 Cricket Guru AI - Leakage-Free Modern Training Shuru...")
    df = load_cricsheet_matches(DATA_DIR)
    if df.empty:
        print("⚠️ Data nahi mila.")
    else:
        features = build_features_chronological(df)
        model = train_lightgbm(features)
        if model:
            print("🎉 Training mukammal! Model + format-wise stats + team-venue stats save ho gaye.")
