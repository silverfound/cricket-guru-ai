import json
import os
import pickle
import glob
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, roc_auc_score, mean_absolute_error
from sklearn.preprocessing import LabelEncoder

# ---------------- CONFIG ----------------
DATA_DIR = "data/cricsheet"
MODEL_DIR = "models"
os.makedirs(MODEL_DIR, exist_ok=True)

# Features jo hum model ko denge
CAT_FEATURES = ["team1", "team2", "venue", "format", "toss_winner", "toss_decision"]
NUM_FEATURES = [
    "team1_strength", "team2_strength", "strength_diff",
    "venue_avg_score", "venue_chase_bias",
    "h2h_team1_win_pct", "form_team1", "form_team2",
    "toss_win_team1", "toss_bat_team1"
]

# ---------------- 1. LOAD & PARSE CRICSHEET JSON ----------------
def load_cricsheet_matches(data_dir):
    """Cricsheet JSON files ko parse karke match-level dataframe banata hai."""
    all_matches = []
    files = glob.glob(os.path.join(data_dir, "*.json"))
    if not files:
        print("⚠️ Koi JSON file nahi mili. Pehle Cricsheet data download karo.")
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
            continue  # draw/tie/no result skip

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

        # Format detect karo
        match_type = info.get("match_type", "T20")
        if "ODI" in match_type.upper():
            fmt = "ODI"
        elif "100" in match_type.upper():
            fmt = "100BALL"
        else:
            fmt = "T20"

        # Basic score extraction (innings se)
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


# ---------------- 2. FEATURE ENGINEERING ----------------
def compute_team_strength(df):
    """Har team ki overall win percentage se strength nikalta hai."""
    team_wins = {}
    team_matches = {}
    for _, row in df.iterrows():
        t1, t2 = row["team1"], row["team2"]
        team_matches[t1] = team_matches.get(t1, 0) + 1
        team_matches[t2] = team_matches.get(t2, 0) + 1
        if row["winner"] == t1:
            team_wins[t1] = team_wins.get(t1, 0) + 1
        else:
            team_wins[t2] = team_wins.get(t2, 0) + 1
    strength = {}
    for team in team_matches:
        strength[team] = team_wins.get(team, 0) / max(1, team_matches[team])
    return strength


def compute_venue_stats(df):
    """Har venue ka average score aur chase bias nikalta hai."""
    venue_stats = {}
    for _, row in df.iterrows():
        v = row["venue"]
        if v not in venue_stats:
            venue_stats[v] = {"scores": [], "chase_wins": 0, "total": 0}
        venue_stats[v]["scores"].append(row["team1_runs"])
        venue_stats[v]["scores"].append(row["team2_runs"])
        venue_stats[v]["total"] += 1
        # Chase win: agar toss_decision bowl aur team2 win
        if row["toss_decision"] == "bowl" and row["winner"] == row["team2"]:
            venue_stats[v]["chase_wins"] += 1
    for v in venue_stats:
        scores = venue_stats[v]["scores"]
        venue_stats[v]["avg_score"] = np.mean(scores) if scores else 160
        venue_stats[v]["chase_bias"] = (venue_stats[v]["chase_wins"] / max(1, venue_stats[v]["total"])) * 100
    return venue_stats


def build_features(df):
    """Match dataframe se model features banata hai."""
    df = df.sort_values("date").reset_index(drop=True)
    strength = compute_team_strength(df)
    venue_stats = compute_venue_stats(df)

    # Rolling form aur H2H ke liye
    team_recent = {}
    h2h = {}

    rows = []
    for idx, row in df.iterrows():
        t1, t2 = row["team1"], row["team2"]
        v = row["venue"]

        # Strength
        s1 = strength.get(t1, 0.5)
        s2 = strength.get(t2, 0.5)

        # Venue
        vs = venue_stats.get(v, {"avg_score": 160, "chase_bias": 0})
        avg_score = vs.get("avg_score", 160)
        chase_bias = vs.get("chase_bias", 0)

        # H2H (last 10)
        key = tuple(sorted([t1, t2]))
        h2h_list = h2h.get(key, [])
        h2h_t1_wins = sum(1 for x in h2h_list[-10:] if x == t1)
        h2h_total = len(h2h_list[-10:])
        h2h_pct = h2h_t1_wins / max(1, h2h_total) if h2h_total > 0 else 0.5

        # Form (last 5)
        f1_list = team_recent.get(t1, [])
        f2_list = team_recent.get(t2, [])
        form1 = sum(f1_list[-5:]) / max(1, len(f1_list[-5:])) if f1_list else 0.5
        form2 = sum(f2_list[-5:]) / max(1, len(f2_list[-5:])) if f2_list else 0.5

        # Toss
        toss_win_team1 = 1 if row["toss_winner"] == t1 else 0
        toss_bat_team1 = 1 if (row["toss_winner"] == t1 and row["toss_decision"] == "bat") else 0

        rows.append({
            "team1": t1,
            "team2": t2,
            "venue": v,
            "format": row["format"],
            "toss_winner": row["toss_winner"],
            "toss_decision": row["toss_decision"],
            "team1_strength": s1,
            "team2_strength": s2,
            "strength_diff": s1 - s2,
            "venue_avg_score": avg_score,
            "venue_chase_bias": chase_bias,
            "h2h_team1_win_pct": h2h_pct,
            "form_team1": form1,
            "form_team2": form2,
            "toss_win_team1": toss_win_team1,
            "toss_bat_team1": toss_bat_team1,
            "team1_won": row["team1_won"]
        })

        # Update history
        if key not in h2h:
            h2h[key] = []
        h2h[key].append(row["winner"])
        if t1 not in team_recent:
            team_recent[t1] = []
        if t2 not in team_recent:
            team_recent[t2] = []
        team_recent[t1].append(1 if row["winner"] == t1 else 0)
        team_recent[t2].append(1 if row["winner"] == t2 else 0)

    return pd.DataFrame(rows)


# ---------------- 3. TRAIN LIGHTGBM ----------------
def train_lightgbm(features_df):
    """LightGBM classifier train karta hai aur model save karta hai."""
    if features_df.empty:
        print("❌ Features khali hain, training nahi ho sakti.")
        return None

    # Categorical encoding
    cat_cols = ["team1", "team2", "venue", "format", "toss_winner", "toss_decision"]
    for col in cat_cols:
        le = LabelEncoder()
        features_df[col] = le.fit_transform(features_df[col].astype(str))
        # Encoder save karo (prediction ke liye)
        with open(os.path.join(MODEL_DIR, f"le_{col}.pkl"), "wb") as f:
            pickle.dump(le, f)

    X = features_df[CAT_FEATURES + NUM_FEATURES]
    y = features_df["team1_won"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    model = lgb.LGBMClassifier(
        n_estimators=300,
        learning_rate=0.05,
        max_depth=6,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42,
        n_jobs=1,  # Render free tier ke liye single thread
        verbose=-1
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

    # Model save
    with open(os.path.join(MODEL_DIR, "lgbm_match_winner.pkl"), "wb") as f:
        pickle.dump(model, f)

    # Feature columns save (prediction ke waqt order match kare)
    with open(os.path.join(MODEL_DIR, "feature_cols.pkl"), "wb") as f:
        pickle.dump(CAT_FEATURES + NUM_FEATURES, f)

    return model


# ---------------- MAIN ----------------
if __name__ == "__main__":
    print("🏏 Cricket Guru AI - Model Training Shuru...")
    df = load_cricsheet_matches(DATA_DIR)
    if df.empty:
        print("⚠️ Data nahi mila. GitHub Actions mein Cricsheet download step check karo.")
    else:
        features = build_features(df)
        model = train_lightgbm(features)
        if model:
            print("🎉 Training mukammal! Model models/ folder mein save ho gaya.")
