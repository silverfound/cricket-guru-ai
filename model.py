# Unified Cricket AI Prediction Model (Trained LightGBM + Real Cricsheet Stats)
# Fallback: Modern 2023-2026 Heuristic (agar model files load na hon)

import math
import os
import json
import pickle
import pandas as pd

MODEL_DIR = "models"

# Fallback team strength ratings (0-100)
TEAM_STRENGTH = {
    "india": 92, "australia": 90, "south africa": 87, "england": 86,
    "new zealand": 85, "pakistan": 82, "sri lanka": 78, "afghanistan": 80,
    "bangladesh": 75, "west indies": 74, "ireland": 68, "zimbabwe": 66,
    "scotland": 65, "netherlands": 64, "namibia": 62, "usa": 60, "oman": 58,
    "united states": 60, "uae": 58, "nepal": 62,
    "india women": 90, "australia women": 94, "england women": 86,
    "south africa women": 82, "new zealand women": 80, "pakistan women": 75,
    "west indies women": 72, "sri lanka women": 70, "bangladesh women": 66,
    "ireland women": 64,
    "mumbai indians": 88, "chennai super kings": 87, "royal challengers bengaluru": 86,
    "kolkata knight riders": 85, "rajasthan royals": 84, "sunrisers hyderabad": 84,
    "gujarat titans": 83, "delhi capitals": 80, "punjab kings": 78, "lucknow super giants": 81,
    "sydney sixers": 84, "perth scorchers": 85, "melbourne stars": 81,
    "brisbane heat": 86, "hobart hurricanes": 82, "adelaide strikers": 80,
    "melbourne renegades": 78, "sydney thunder": 80,
    "lahore qalandars": 82, "multan sultans": 84, "islamabad united": 83,
    "karachi kings": 79, "peshawar zalmi": 81, "quetta gladiators": 78,
}

VENUES = {
    "sharjah": {"t20_avg": 165, "odi_avg": 280, "100_avg": 135, "chase_bias": 5.0, "pitch": "flat/dew"},
    "dubai": {"t20_avg": 155, "odi_avg": 265, "100_avg": 128, "chase_bias": 3.5, "pitch": "slow/flat"},
    "abu dhabi": {"t20_avg": 160, "odi_avg": 270, "100_avg": 132, "chase_bias": 2.5, "pitch": "flat"},
    "gaba": {"t20_avg": 175, "odi_avg": 295, "100_avg": 142, "chase_bias": -4.0, "pitch": "bouncy/pace"},
    "perth": {"t20_avg": 170, "odi_avg": 290, "100_avg": 138, "chase_bias": -2.0, "pitch": "fast/bouncy"},
    "mcg": {"t20_avg": 165, "odi_avg": 285, "100_avg": 134, "chase_bias": 1.0, "pitch": "large ground"},
    "sydney": {"t20_avg": 162, "odi_avg": 278, "100_avg": 132, "chase_bias": 1.5, "pitch": "balanced"},
    "wankhede": {"t20_avg": 180, "odi_avg": 295, "100_avg": 145, "chase_bias": 2.0, "pitch": "flat/high scoring"},
    "chinnaswamy": {"t20_avg": 190, "odi_avg": 305, "100_avg": 150, "chase_bias": 3.0, "pitch": "very flat"},
    "eden gardens": {"t20_avg": 170, "odi_avg": 280, "100_avg": 136, "chase_bias": 1.0, "pitch": "balanced"},
    "cuttack": {"t20_avg": 168, "odi_avg": 282, "100_avg": 136, "chase_bias": 2.0, "pitch": "balanced"},
    "barabati": {"t20_avg": 168, "odi_avg": 282, "100_avg": 136, "chase_bias": 2.0, "pitch": "balanced"},
    "benoni": {"t20_avg": 158, "odi_avg": 270, "100_avg": 128, "chase_bias": 3.0, "pitch": "pace/bounce"},
    "willowmoore": {"t20_avg": 158, "odi_avg": 270, "100_avg": 128, "chase_bias": 3.0, "pitch": "pace/bounce"},
    "mirpur": {"t20_avg": 150, "odi_avg": 255, "100_avg": 125, "chase_bias": 1.0, "pitch": "slow/turning"},
    "peshawar": {"t20_avg": 172, "odi_avg": 285, "100_avg": 138, "chase_bias": 2.0, "pitch": "flat"},
    "lords": {"t20_avg": 160, "odi_avg": 275, "100_avg": 130, "chase_bias": -1.0, "pitch": "seam/swing"},
    "karachi": {"t20_avg": 168, "odi_avg": 275, "100_avg": 136, "chase_bias": 1.5, "pitch": "balanced"},
    "lahore": {"t20_avg": 170, "odi_avg": 278, "100_avg": 138, "chase_bias": 2.0, "pitch": "flat"},
    "colombo": {"t20_avg": 155, "odi_avg": 265, "100_avg": 128, "chase_bias": 1.0, "pitch": "spin/slow"},
    "default": {"t20_avg": 165, "odi_avg": 280, "100_avg": 134, "chase_bias": 0.0, "pitch": "balanced"},
}

# ---------------- LOAD TRAINED ARTIFACTS ----------------
_LGBM_MODEL = None
_FEATURE_COLS = None
_ENCODERS = {}
_STATS = {}
_STATS_LOWER = {}

def _load_artifacts():
    global _LGBM_MODEL, _FEATURE_COLS, _ENCODERS, _STATS, _STATS_LOWER
    try:
        m_path = os.path.join(MODEL_DIR, "lgbm_match_winner.pkl")
        f_path = os.path.join(MODEL_DIR, "feature_cols.pkl")
        s_path = os.path.join(MODEL_DIR, "stats.json")

        if os.path.exists(m_path) and os.path.exists(f_path):
            with open(m_path, "rb") as f:
                _LGBM_MODEL = pickle.load(f)
            with open(f_path, "rb") as f:
                _FEATURE_COLS = pickle.load(f)

        for col in ["team1", "team2", "venue", "format", "toss_winner", "toss_decision"]:
            p = os.path.join(MODEL_DIR, f"le_{col}.pkl")
            if os.path.exists(p):
                with open(p, "rb") as f:
                    _ENCODERS[col] = pickle.load(f)

        if os.path.exists(s_path):
            with open(s_path, "r", encoding="utf-8") as f:
                _STATS = json.load(f)

            for k, v in (_STATS.get("team_strength") or {}).items():
                _STATS_LOWER[("strength", norm(k))] = float(v)
            for k, v in (_STATS.get("venue_stats") or {}).items():
                _STATS_LOWER[("venue", norm(k))] = v
            for k, v in (_STATS.get("recent_form") or {}).items():
                _STATS_LOWER[("form", norm(k))] = v
            for k, v in (_STATS.get("h2h") or {}).items():
                _STATS_LOWER[("h2h", norm(k))] = v
    except Exception as e:
        print("Model artifacts load warning:", e)

_load_artifacts()


def norm(name):
    return str(name or "").strip().lower()


def get_strength(team):
    t = norm(team)
    if not t:
        return 72.0
    if ("strength", t) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength", t)]) * 100.0
    if t in TEAM_STRENGTH:
        return float(TEAM_STRENGTH[t])

    keys = sorted(TEAM_STRENGTH.keys(), key=len, reverse=True)
    if "women" in t:
        for k in keys:
            if "women" in k and (k in t or t in k):
                return float(TEAM_STRENGTH[k])
    for k in keys:
        if "women" not in k and (k in t or t in k):
            return float(TEAM_STRENGTH[k])
    return 72.0


def get_strength_ratio(team):
    """0..1 ratio for LightGBM features"""
    t = norm(team)
    if ("strength", t) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength", t)])
    # fallback convert 0-100 to rough 0..1 around 0.5
    return max(0.15, min(0.85, get_strength(team) / 160.0))


def get_venue(venue):
    v = norm(venue)
    if ("venue", v) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", v)]
        return v, {
            "t20_avg": vs.get("avg_score", 165),
            "odi_avg": vs.get("avg_score", 165) * 1.65,
            "100_avg": vs.get("avg_score", 165) * 0.82,
            "chase_bias": (vs.get("chase_bias", 50.0) - 50.0) * 0.2,
            "pitch": "cricsheet/balanced"
        }
    keys = sorted(VENUES.keys(), key=len, reverse=True)
    for k in keys:
        if k != "default" and (k in v or v in k):
            return k, VENUES[k]
    return "default", VENUES["default"]


def get_stats_venue_raw(venue):
    v = norm(venue)
    if ("venue", v) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", v)]
        return float(vs.get("avg_score", 165.0)), float(vs.get("chase_bias", 50.0))
    # fallback derived
    _, vd = get_venue(venue)
    return float(vd["t20_avg"]), 50.0 + float(vd["chase_bias"]) * 2.5


def get_stats_h2h_pct(team1, team2):
    t1, t2 = norm(team1), norm(team2)
    k1 = norm(f"{team1}||{team2}")
    k2 = norm(f"{team2}||{team1}")
    if ("h2h", k1) in _STATS_LOWER:
        d = _STATS_LOWER[("h2h", k1)]
        total = d.get("total", 0)
        return (d.get("t1_wins", 0) / total) if total > 0 else 0.5
    if ("h2h", k2) in _STATS_LOWER:
        d = _STATS_LOWER[("h2h", k2)]
        total = d.get("total", 0)
        # k2 has team2 as t1, team1 as t2 => invert
        return ((total - d.get("t1_wins", 0)) / total) if total > 0 else 0.5
    # try sorted lower keys
    for key, d in (_STATS.get("h2h") or {}).items():
        parts = key.split("||")
        if len(parts) == 2:
            a, b = norm(parts[0]), norm(parts[1])
            if (a == t1 and b == t2) or (a == t2 and b == t1):
                total = d.get("total", 0)
                wins = d.get("t1_wins", 0)
                if a == t2 and b == t1:
                    wins = total - wins
                return (wins / total) if total > 0 else 0.5
    return 0.5


def get_stats_form(team):
    t = norm(team)
    if ("form", t) in _STATS_LOWER:
        arr = _STATS_LOWER[("form", t)]
        if arr:
            return sum(arr) / len(arr)
    return 0.5


def safe_encode(col, val):
    le = _ENCODERS.get(col)
    if le is None:
        return 0
    try:
        return int(le.transform([str(val)])[0])
    except Exception:
        # try case-insensitive match
        try:
            classes = list(le.classes_)
            v_norm = norm(val)
            for i, c in enumerate(classes):
                if norm(c) == v_norm:
                    return i
        except Exception:
            pass
        return 0


def format_info(fmt_raw):
    f = norm(fmt_raw)
    if "odi" in f or "50" in f:
        return "ODI", 50, 300, 6
    if "100" in f or "hundred" in f:
        return "100BALL", 20, 100, 5
    return "T20", 20, 120, 6


def overs_to_balls(overs, balls_per_over):
    full = int(overs)
    frac = overs - full
    extra = int(round(frac * 10))
    if extra >= balls_per_over:
        extra = balls_per_over - 1
    return full * balls_per_over + extra


def balls_to_overs_str(balls, balls_per_over):
    ov = balls // balls_per_over
    rem = balls % balls_per_over
    return f"{ov}.{rem}" if rem else f"{ov}"


def curve_fractions(fmt):
    if fmt == "ODI":
        return {10: 0.21, 20: 0.40, 30: 0.57, 35: 0.66, 40: 0.76, 50: 1.00}
    if fmt == "100BALL":
        return {25: 0.24, 50: 0.47, 75: 0.72, 100: 1.00}
    return {6: 0.29, 10: 0.47, 15: 0.71, 20: 1.00}


def sigmoid(z):
    return 100.0 / (1.0 + math.exp(-z))


def calculate_prediction(
    team1: str,
    team2: str,
    format_type: str = "T20",
    venue: str = "default",
    toss_winner: str = None,
    toss_decision: str = None,
    h2h_team1_wins: int = None,
    h2h_total: int = None,
    form_team1_wins: int = None,
    form_team2_wins: int = None
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue)

    t1_n, t2_n = norm(team1), norm(team2)

    # Real stats from Cricsheet
    s1_ratio = get_strength_ratio(team1)
    s2_ratio = get_strength_ratio(team2)
    venue_avg_raw, venue_chase_raw = get_stats_venue_raw(venue)
    h2h_pct = get_stats_h2h_pct(team1, team2)
    form1_ratio = get_stats_form(team1)
    form2_ratio = get_stats_form(team2)

    tw = toss_winner or ""
    td = (toss_decision or "").lower()
    if td not in ["bat", "bowl"]:
        td = "bat"

    toss_win_team1 = 1 if (tw and (norm(tw) in t1_n or t1_n in norm(tw))) else 0
    toss_bat_team1 = 1 if (toss_win_team1 == 1 and td == "bat") else 0

    # Domain deltas for step-by-step breakdown
    raw_deltas = []

    # 1. Team strength
    d_strength = (s1_ratio - s2_ratio) * 60.0
    d_strength = max(-25.0, min(25.0, d_strength))
    raw_deltas.append(("Modern Team Strength (Trained 2023-2026 Stats)", d_strength))

    # 2. Venue / chase pitch factor
    chasing_team = None
    if tw and td:
        is_bowl = td in ["bowl", "field", "chase"]
        is_bat = td in ["bat", "defend"]
        if is_bowl:
            chasing_team = 1 if toss_win_team1 == 1 else (2 if (norm(tw) in t2_n or t2_n in norm(tw)) else None)
        elif is_bat:
            chasing_team = 2 if toss_win_team1 == 1 else (1 if (norm(tw) in t2_n or t2_n in norm(tw)) else None)
    chase_adv = (venue_chase_raw - 50.0) * 0.12
    if chasing_team == 1:
        d_venue = chase_adv
    elif chasing_team == 2:
        d_venue = -chase_adv
    else:
        d_venue = 0.0
    raw_deltas.append((f"Venue/Pitch ({v_key}: {v_data['pitch']})", d_venue))

    # 3. Toss factor
    d_toss = 1.5 if toss_win_team1 == 1 else (-1.5 if tw else 0.0)
    raw_deltas.append((f"Toss Factor ({toss_winner or 'N/A'} chose {toss_decision or 'N/A'})", d_toss))

    # 4. H2H
    d_h2h = (h2h_pct - 0.5) * 16.0
    raw_deltas.append(("Head-to-Head (Trained Last 10)", d_h2h))

    # 5. Recent Form
    d_form = (form1_ratio - form2_ratio) * 14.0
    raw_deltas.append(("Recent Form (Trained Last 5)", d_form))

    # ---------------- TRAINED LIGHTGBM PREDICTION ----------------
    prob1 = None
    used_lgbm = False
    if _LGBM_MODEL is not None and _FEATURE_COLS is not None:
        try:
            feat_map = {
                "team1": safe_encode("team1", team1),
                "team2": safe_encode("team2", team2),
                "venue": safe_encode("venue", venue),
                "format": safe_encode("format", fmt),
                "toss_winner": safe_encode("toss_winner", toss_winner or team1),
                "toss_decision": safe_encode("toss_decision", td),
                "team1_strength": s1_ratio,
                "team2_strength": s2_ratio,
                "strength_diff": s1_ratio - s2_ratio,
                "venue_avg_score": venue_avg_raw,
                "venue_chase_bias": venue_chase_raw,
                "h2h_team1_win_pct": h2h_pct,
                "form_team1": form1_ratio,
                "form_team2": form2_ratio,
                "toss_win_team1": toss_win_team1,
                "toss_bat_team1": toss_bat_team1
            }
            row = [feat_map.get(c, 0) for c in _FEATURE_COLS]
            X_df = pd.DataFrame([row], columns=_FEATURE_COLS)
            p = float(_LGBM_MODEL.predict_proba(X_df)[0][1]) * 100.0
            prob1 = max(2.0, min(98.0, p))
            used_lgbm = True
        except Exception as e:
            print("LightGBM predict fallback:", e)
            prob1 = None

    # Fallback heuristic if model unavailable
    if prob1 is None:
        prob1 = 50.0
        for _, d in raw_deltas:
            prob1 += d
        prob1 = max(2.0, min(98.0, prob1))

    # Scale deltas so step-by-step reaches exact trained model prob
    total_raw = sum(d for _, d in raw_deltas)
    needed_total = prob1 - 50.0
    if abs(total_raw) > 1e-6:
        scale = needed_total / total_raw
    else:
        scale = 1.0 if not raw_deltas else needed_total / len(raw_deltas)

    factors = []
    cur_prob = 50.0
    for name, d in raw_deltas:
        before1 = round(cur_prob, 2)
        before2 = round(100.0 - cur_prob, 2)
        adj_d = d * scale
        cur_prob = max(2.0, min(98.0, cur_prob + adj_d))
        after1 = round(cur_prob, 2)
        after2 = round(100.0 - cur_prob, 2)
        factors.append({
            "factor": name,
            "team1_before_pct": before1,
            "team2_before_pct": before2,
            "team1_effect_pct": round(adj_d, 2),
            "team2_effect_pct": round(-adj_d, 2),
            "team1_after_pct": after1,
            "team2_after_pct": after2
        })

    prob1 = round(prob1, 2)
    prob2 = round(100.0 - prob1, 2)

    # Score projection using venue real average + strength
    if fmt == "ODI":
        base_avg = v_data["odi_avg"]
    elif fmt == "100BALL":
        base_avg = v_data["100_avg"]
    else:
        base_avg = v_data["t20_avg"]
        if ("venue", norm(venue)) in _STATS_LOWER:
            base_avg = float(_STATS_LOWER[("venue", norm(venue))].get("avg_score", base_avg))

    avg_strength = (get_strength(team1) + get_strength(team2)) / 2.0
    projected_total = int(round(base_avg + (avg_strength - 78.0) * 0.75))

    fracs = curve_fractions(fmt)
    progression = {}
    for cp, frac in fracs.items():
        if fmt == "100BALL":
            progression[f"{cp} balls"] = int(round(projected_total * frac))
        else:
            progression[f"{cp} overs"] = int(round(projected_total * frac))
    if fmt == "100BALL":
        progression["100 balls"] = projected_total
    else:
        progression[f"{max_overs} overs"] = projected_total

    return {
        "match": f"{team1} vs {team2} ({fmt}) @ {venue}",
        "model_source": "trained_lightgbm" if used_lgbm else "heuristic_fallback",
        "base_probability_pct": {team1: 50.0, team2: 50.0},
        "win_probability_pct": {team1: prob1, team2: prob2},
        "factor_breakdown_pct": factors,
        "score_projection": {
            "projected_total": projected_total,
            "overs_forecast": progression
        }
    }


def project_from_current_state(
    format_type: str = "T20",
    current_overs: float = 6.0,
    current_runs: int = 50,
    current_wickets: int = 2,
    team_strength: float = None,
    venue: str = "default",
    target: int = None,
    current_balls: int = None,
    batting_team: str = "Batting Team",
    bowling_team: str = "Bowling Team",
    chasing_team_strength: float = None
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue)

    if current_balls is not None:
        balls_bowled = int(current_balls)
    else:
        if fmt == "100BALL":
            balls_bowled = int(round(current_overs * 5))
        else:
            balls_bowled = overs_to_balls(current_overs, bpo)

    balls_bowled = max(1, min(max_balls, balls_bowled))
    balls_left = max(0, max_balls - balls_bowled)
    wickets_left = max(1, 10 - current_wickets)

    # Real venue par score from stats/trained or fallback
    venue_avg_raw, venue_chase_raw = get_stats_venue_raw(venue)
    if fmt == "ODI":
        par_total = v_data["odi_avg"]
    elif fmt == "100BALL":
        par_total = v_data["100_avg"]
    else:
        par_total = venue_avg_raw if ("venue", norm(venue)) in _STATS_LOWER else v_data["t20_avg"]

    # Use real team strength if team name provided
    if chasing_team_strength is not None:
        str_val = chasing_team_strength
    elif batting_team and batting_team != "Batting Team":
        str_val = get_strength(batting_team)
    elif team_strength is not None:
        str_val = team_strength
    else:
        str_val = 78.0

    par_total_adj = par_total * (1.0 + (str_val - 78.0) * 0.004)

    crr = (current_runs / balls_bowled) * bpo if balls_bowled > 0 else 0.0
    base_rr = (par_total_adj / max_overs) * bpo if fmt != "100BALL" else (par_total_adj / max_balls)
    progress = balls_bowled / max_balls
    blend = 0.35 + 0.45 * progress
    expected_rr_per_ball = ((crr * blend) + ((base_rr / bpo) * (1.0 - blend))) / bpo

    death_start = 0.75
    wicket_factor = 0.75 + (wickets_left / 10.0) * 0.35
    remaining_runs_est = balls_left * expected_rr_per_ball * wicket_factor

    if progress > death_start and wickets_left >= 5:
        remaining_runs_est *= 1.10

    final_projected = int(round(current_runs + remaining_runs_est))
    chase_bias_centered = (venue_chase_raw - 50.0) * 0.12

    if target is not None:
        runs_needed = max(0, target - current_runs + 1)
        req_rate = ((runs_needed / balls_left) * bpo) if balls_left > 0 else (99.0 if runs_needed > 0 else 0.0)
        par_rate = (par_total_adj / max_overs) if fmt != "100BALL" else (par_total_adj / max_balls * bpo)
        rate_diff = req_rate - par_rate

        z = (
            -0.42 * rate_diff
            + 0.22 * (wickets_left - 5.0)
            + chase_bias_centered
            + ((str_val - 78.0) * 0.025)
            + 0.10
        )
        if runs_needed <= 0:
            chase_pct = 99.5
        elif balls_left == 0:
            chase_pct = 0.5
        else:
            chase_pct = sigmoid(z)
        chase_pct = max(1.0, min(99.0, chase_pct))

        return {
            "format": fmt,
            "mode": "chase",
            "current_state": f"{current_runs}/{current_wickets} in {balls_to_overs_str(balls_bowled, bpo)} overs",
            "venue": v_key,
            "chase_target": target,
            "runs_needed": runs_needed,
            "balls_left": balls_left,
            "required_run_rate": round(req_rate, 2),
            "par_run_rate": round(par_rate, 2),
            "win_probability_pct": {
                batting_team: round(chase_pct, 2),
                bowling_team: round(100.0 - chase_pct, 2)
            }
        }

    diff_vs_par = final_projected - par_total_adj
    z_first = (
        (diff_vs_par / 16.0)
        + ((wickets_left - 5.0) * 0.15)
        - chase_bias_centered
        + ((str_val - 78.0) * 0.015)
        + 0.10
    )
    bat_win_pct = sigmoid(z_first)
    if balls_left == 0:
        bat_win_pct = sigmoid((diff_vs_par / 10.0) + 0.25)
    bat_win_pct = max(5.0, min(95.0, bat_win_pct))

    forecasts = {}
    if fmt == "100BALL":
        checkpoints = [(25, "25 balls"), (50, "50 balls"), (75, "75 balls"), (100, "100 balls")]
        for cp_balls, label in checkpoints:
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / max(1, balls_left)
                est = int(round(current_runs + remaining_runs_est * rem_frac))
                forecasts[label] = est
        if balls_bowled < 100:
            forecasts["100 balls"] = final_projected
    else:
        ov_list = (10, 20, 30, 35, 40, 50) if fmt == "ODI" else (6, 10, 15, 20)
        for ov in ov_list:
            cp_balls = ov * bpo
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / max(1, balls_left)
                est = int(round(current_runs + remaining_runs_est * rem_frac))
                forecasts[f"{ov} overs"] = est
        if balls_bowled < max_balls:
            forecasts[f"{max_overs} overs"] = final_projected

    return {
        "format": fmt,
        "mode": "first_innings",
        "current_state": f"{current_runs}/{current_wickets} in {balls_to_overs_str(balls_bowled, bpo)} overs",
        "venue": v_key,
        "par_score": int(round(par_total_adj)),
        "projected_final_score": final_projected,
        "updated_forecasts": forecasts,
        "win_probability_pct": {
            batting_team: round(bat_win_pct, 2),
            bowling_team: round(100.0 - bat_win_pct, 2)
        }
    }
