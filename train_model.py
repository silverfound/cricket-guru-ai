import json
import os
import pickle
import glob
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.preprocessing import LabelEncoder

DATA_DIR = "data/cricsheet"
MODEL_DIR = "models"
os.makedirs(MODEL_DIR, exist_ok=True)

CAT_FEATURES = ["team1", "team2", "venue", "format", "toss_winner", "toss_decision"]
NUM_FEATURES = [
    "team1_strength", "team2_strength", "strength_diff",
    "venue_avg_score", "venue_chase_bias",
    "h2h_team1_win_pct", "form_team1", "form_team2",
    "toss_win_team1", "toss_bat_team1"
]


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

        info = data.get("info", {})
        outcome = info.get("outcome", {})
        winner = outcome.get("winner")
        if not winner:
            continue

        teams = info.get("teams", [])
        if len(teams) < 2:
            continue
        team1, team2 = teams[0], teams[1]

        venue = info.get("venue", "unknown")
        dates = info.get("dates", [])
        match_date = dates[0] if dates else "2023-01-01"

        toss = info.get("toss", {})
        toss_winner = toss.get("winner", team1)
        toss_decision = toss.get("decision", "bat")

        match_type = info.get("match_type", "T20")
        if "ODI" in match_type.upper():
            fmt = "ODI"
        elif "100" in match_type.upper():
            fmt = "100BALL"
        else:
            fmt = "T20"

        innings = data.get("innings", [])
        team1_runs = 0
        team2_runs = 0
        for inn in innings:
            team = inn.get("team", "")
            runs = 0
            for over in inn.get("overs", []):
                for delivery in over.get("deliveries", []):
                    runs += delivery.get("runs", {}).get("total", 0)
            if team == team1:
                team1_runs += runs
            elif team == team2:
                team2_runs += runs

        all_matches.append({
            "match_id": os.path.basename(file).replace(".json", ""),
            "date": match_date,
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
    print(f"✅ {len(df)} matches load hue.")
    return df


def compute_team_strength(df):
    wins, matches = {}, {}
    fmt_wins, fmt_matches = {}, {}
    for _, row in df.iterrows():
        t1, t2, w, f = row["team1"], row["team2"], row["winner"], row["format"]
        for t in (t1, t2):
            matches[t] = matches.get(t, 0) + 1
            fmt_matches.setdefault(f, {})[t] = fmt_matches.get(f, {}).get(t, 0) + 1
        if w == t1:
            wins[t1] = wins.get(t1, 0) + 1
            fmt_wins.setdefault(f, {})[t1] = fmt_wins.get(f, {}).get(t1, 0) + 1
        else:
            wins[t2] = wins.get(t2, 0) + 1
            fmt_wins.setdefault(f, {})[t2] = fmt_wins.get(f, {}).get(t2, 0) + 1

    overall = {t: wins.get(t, 0) / max(1, matches[t]) for t in matches}
    by_fmt = {}
    for f, tm in fmt_matches.items():
        by_fmt[f] = {}
        for t, m in tm.items():
            if m >= 5:
                by_fmt[f][t] = fmt_wins.get(f, {}).get(t, 0) / m
    return overall, by_fmt


def compute_venue_stats(df):
    venue_stats = {}
    for _, row in df.iterrows():
        v = row["venue"]
        fmt = row["format"]
        if v not in venue_stats:
            venue_stats[v] = {
                "scores": [], "chase_wins": 0, "total": 0, "by_format": {}
            }
        venue_stats[v]["scores"].append(row["team1_runs"])
        venue_stats[v]["scores"].append(row["team2_runs"])
        venue_stats[v]["total"] += 1
        if row["toss_decision"] == "bowl" and row["winner"] == row["team2"]:
            venue_stats[v]["chase_wins"] += 1

        fobj = venue_stats[v]["by_format"].setdefault(fmt, {"scores": [], "chase_wins": 0, "total": 0})
        fobj["scores"].append(row["team1_runs"])
        fobj["scores"].append(row["team2_runs"])
        fobj["total"] += 1
        if row["toss_decision"] == "bowl" and row["winner"] == row["team2"]:
            fobj["chase_wins"] += 1

    for v, obj in venue_stats.items():
        scores = obj.pop("scores", [])
        obj["avg_score"] = float(np.mean(scores)) if scores else 160.0
        obj["chase_bias"] = (obj["chase_wins"] / max(1, obj["total"])) * 100.0

        fmt_clean = {}
        for fmt, fobj in obj["by_format"].items():
            fs = fobj.pop("scores", [])
            fmt_clean[fmt] = {
                "avg_score": float(np.mean(fs)) if fs else obj["avg_score"],
                "chase_bias": (fobj["chase_wins"] / max(1, fobj["total"])) * 100.0,
                "total": fobj["total"]
            }
        obj["by_format"] = fmt_clean
    return venue_stats


def build_features(df, strength, strength_by_fmt, venue_stats):
    df = df.sort_values("date").reset_index(drop=True)
    team_recent = {}
    h2h = {}
    rows = []

    for _, row in df.iterrows():
        t1, t2 = row["team1"], row["team2"]
        v = row["venue"]
        fmt = row["format"]

        s1 = strength_by_fmt.get(fmt, {}).get(t1, strength.get(t1, 0.5))
        s2 = strength_by_fmt.get(fmt, {}).get(t2, strength.get(t2, 0.5))

        vs = venue_stats.get(v, {})
        fobj = (vs.get("by_format") or {}).get(fmt)
        if fobj and fobj.get("total", 0) >= 10:
            avg_score = fobj["avg_score"]
            chase_bias = fobj["chase_bias"]
        else:
            avg_score = vs.get("avg_score", 160.0)
            chase_bias = vs.get("chase_bias", 50.0)

        key = tuple(sorted([t1, t2]))
        h2h_list = h2h.get(key, [])
        h2h_t1_wins = sum(1 for x in h2h_list[-10:] if x == t1)
        h2h_total = len(h2h_list[-10:])
        h2h_pct = h2h_t1_wins / max(1, h2h_total) if h2h_total > 0 else 0.5

        f1_list = team_recent.get(t1, [])
        f2_list = team_recent.get(t2, [])
        form1 = sum(f1_list[-5:]) / max(1, len(f1_list[-5:])) if f1_list else 0.5
        form2 = sum(f2_list[-5:]) / max(1, len(f2_list[-5:])) if f2_list else 0.5

        toss_win_team1 = 1 if row["toss_winner"] == t1 else 0
        toss_bat_team1 = 1 if (row["toss_winner"] == t1 and row["toss_decision"] == "bat") else 0

        rows.append({
            "team1": t1, "team2": t2, "venue": v, "format": fmt,
            "toss_winner": row["toss_winner"], "toss_decision": row["toss_decision"],
            "team1_strength": s1, "team2_strength": s2, "strength_diff": s1 - s2,
            "venue_avg_score": avg_score, "venue_chase_bias": chase_bias,
            "h2h_team1_win_pct": h2h_pct, "form_team1": form1, "form_team2": form2,
            "toss_win_team1": toss_win_team1, "toss_bat_team1": toss_bat_team1,
            "team1_won": row["team1_won"]
        })

        if key not in h2h:
            h2h[key] = []
        h2h[key].append(row["winner"])
        if t1 not in team_recent:
            team_recent[t1] = []
        if t2 not in team_recent:
            team_recent[t2] = []
        team_recent[t1].append(1 if row["winner"] == t1 else 0)
        team_recent[t2].append(1 if row["winner"] == t2 else 0)

    h2h_json = {}
    for k, winners in h2h.items():
        t1, t2 = k
        last10 = winners[-10:]
        h2h_json[f"{t1}||{t2}"] = {
            "total": len(last10),
            "t1_wins": sum(1 for w in last10 if w == t1)
        }

    recent_json = {t: vals[-5:] for t, vals in team_recent.items()}

    stats = {
        "team_strength": strength,
        "team_strength_by_format": strength_by_fmt,
        "venue_stats": venue_stats,
        "h2h": h2h_json,
        "recent_form": recent_json
    }
    with open(os.path.join(MODEL_DIR, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    return pd.DataFrame(rows), stats


def train_lightgbm(features_df):
    if features_df.empty:
        print("❌ Features khali hain.")
        return None

    for col in CAT_FEATURES:
        le = LabelEncoder()
        features_df[col] = le.fit_transform(features_df[col].astype(str))
        with open(os.path.join(MODEL_DIR, f"le_{col}.pkl"), "wb") as f:
            pickle.dump(le, f)

    X = features_df[CAT_FEATURES + NUM_FEATURES]
    y = features_df["team1_won"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    model = lgb.LGBMClassifier(
        n_estimators=300, learning_rate=0.05, max_depth=6, num_leaves=31,
        subsample=0.8, colsample_bytree=0.8, random_state=42, n_jobs=1, verbose=-1
    )

    model.fit(
        X_train, y_train,
        eval_set=[(X_test, y_test)],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(0)]
    )

    y_pred = model.predict(X_test)
    y_prob = model.predict_proba(X_test)[:, 1]
    print(f"✅ LightGBM Accuracy: {accuracy_score(y_test, y_pred):.4f}")
    print(f"✅ LightGBM AUC: {roc_auc_score(y_test, y_prob):.4f}")

    with open(os.path.join(MODEL_DIR, "lgbm_match_winner.pkl"), "wb") as f:
        pickle.dump(model, f)

    with open(os.path.join(MODEL_DIR, "feature_cols.pkl"), "wb") as f:
        pickle.dump(CAT_FEATURES + NUM_FEATURES, f)

    return model


if __name__ == "__main__":
    print("🏏 Cricket Guru AI - Model Training Shuru...")
    df = load_cricsheet_matches(DATA_DIR)
    if df.empty:
        print("⚠️ Data nahi mila.")
    else:
        strength, strength_by_fmt = compute_team_strength(df)
        venue_stats = compute_venue_stats(df)
        features, stats = build_features(df, strength, strength_by_fmt, venue_stats)
        model = train_lightgbm(features)
        if model:
            print("🎉 Training mukammal! Format-wise stats.json save ho gaya.")
