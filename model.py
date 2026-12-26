# Unified Cricket AI Prediction Model (Trained LightGBM + Real TreeSHAP Explanations)
# Fallback: Modern 2023-2026 Heuristic (agar model files load na hon)

import math
import os
import json
import pickle
import pandas as pd

MODEL_DIR = "models"

# Fallback ratings (0-100) agar stats.json load na ho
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

_LGBM_MODEL = None
_FEATURE_COLS = None
_ENCODERS = {}
_STATS = {}
_STATS_LOWER = {}
_VENUE_KEYS = []
_TEAM_KEYS = []


def norm(name):
    return str(name or "").strip().lower()


def _load_artifacts():
    global _LGBM_MODEL, _FEATURE_COLS, _ENCODERS, _STATS, _STATS_LOWER, _VENUE_KEYS, _TEAM_KEYS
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
                _VENUE_KEYS.append(norm(k))
            for k, v in (_STATS.get("recent_form") or {}).items():
                _STATS_LOWER[("form", norm(k))] = v
                _TEAM_KEYS.append(norm(k))
            for k, v in (_STATS.get("h2h") or {}).items():
                _STATS_LOWER[("h2h", norm(k))] = v

            _VENUE_KEYS = sorted(set(_VENUE_KEYS), key=len, reverse=True)
            _TEAM_KEYS = sorted(set(_TEAM_KEYS), key=len, reverse=True)
    except Exception as e:
        print("Model artifacts load warning:", e)


_load_artifacts()


def _match_key(query, keys):
    q = norm(query)
    if not q:
        return None
    if q in keys:
        return q
    # Comma se pehle ground/title check karo
    q_first = norm(q.split(",")[0])
    if q_first in keys:
        return q_first
    # Substring partial match (longest first)
    for k in keys:
        if k and (k in q or q in k or (len(q_first) > 3 and (k in q_first or q_first in k))):
            return k
    return None


def get_strength(team):
    t = norm(team)
    if not t:
        return 72.0
    mk = _match_key(t, _TEAM_KEYS)
    if mk and ("strength", mk) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength", mk)]) * 100.0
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
    t = norm(team)
    mk = _match_key(t, _TEAM_KEYS)
    if mk and ("strength", mk) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength", mk)])
    return max(0.15, min(0.85, get_strength(team) / 160.0))


def get_venue(venue):
    v = norm(venue)
    mk = _match_key(v, _VENUE_KEYS)
    if mk and ("venue", mk) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", mk)]
        avg = float(vs.get("avg_score", 165.0))
        return mk, {
            "t20_avg": avg,
            "odi_avg": avg * 1.65,
            "100_avg": avg * 0.82,
            "chase_bias": (float(vs.get("chase_bias", 50.0)) - 50.0) * 0.2,
            "pitch": "cricsheet/trained"
        }
    keys = sorted(VENUES.keys(), key=len, reverse=True)
    for k in keys:
        if k != "default" and (k in v or v in k):
            return k, VENUES[k]
    return "default", VENUES["default"]


def get_stats_venue_raw(venue):
    v = norm(venue)
    mk = _match_key(v, _VENUE_KEYS)
    if mk and ("venue", mk) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", mk)]
        return float(vs.get("avg_score", 165.0)), float(vs.get("chase_bias", 50.0))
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
        return ((total - d.get("t1_wins", 0)) / total) if total > 0 else 0.5

    # Partial match fallback
    m1 = _match_key(t1, _TEAM_KEYS) or t1
    m2 = _match_key(t2, _TEAM_KEYS) or t2
    for key, d in (_STATS.get("h2h") or {}).items():
        parts = key.split("||")
        if len(parts) == 2:
            a, b = norm(parts[0]), norm(parts[1])
            if (a == m1 and b == m2) or (a == t1 and b == t2):
                total = d.get("total", 0)
                wins = d.get("t1_wins", 0)
                return (wins / total) if total > 0 else 0.5
            if (a == m2 and b == m1) or (a == t2 and b == t1):
                total = d.get("total", 0)
                wins = total - d.get("t1_wins", 0)
                return (wins / total) if total > 0 else 0.5
    return 0.5


def get_stats_form(team):
    t = norm(team)
    mk = _match_key(t, _TEAM_KEYS)
    if mk and ("form", mk) in _STATS_LOWER:
        arr = _STATS_LOWER[("form", mk)]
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
        try:
            classes = list(le.classes_)
            v_norm = norm(val)
            for i, c in enumerate(classes):
                if norm(c) == v_norm:
                    return i
            for i, c in enumerate(classes):
                if v_norm and (v_norm in norm(c) or norm(c) in v_norm):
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
    if z > 20:
        return 100.0
    if z < -20:
        return 0.0
    return 100.0 / (1.0 + math.exp(-z))


def logit(p):
    p = max(1e-4, min(1.0 - 1e-4, p))
    return math.log(p / (1.0 - p))


def _build_feature_row(team1, team2, fmt, venue, toss_winner, toss_decision):
    s1_ratio = get_strength_ratio(team1)
    s2_ratio = get_strength_ratio(team2)
    venue_avg_raw, venue_chase_raw = get_stats_venue_raw(venue)
    h2h_pct = get_stats_h2h_pct(team1, team2)
    form1_ratio = get_stats_form(team1)
    form2_ratio = get_stats_form(team2)

    t1_n, t2_n = norm(team1), norm(team2)
    tw = toss_winner or ""
    td = (toss_decision or "bat").lower()
    if td not in ["bat", "bowl"]:
        td = "bat"

    toss_win_team1 = 1 if (tw and (norm(tw) in t1_n or t1_n in norm(tw))) else 0
    toss_bat_team1 = 1 if (toss_win_team1 == 1 and td == "bat") else 0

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
    return feat_map


def _get_lgbm_shap(team1, team2, fmt, venue, toss_winner, toss_decision):
    """
    LightGBM TreeSHAP contributions in log-odds space.
    Agar toss_winner None ho (pre-toss), dono toss scenarios ka average lete hain.
    Returns: (contrib_dict, base_logit, final_prob_pct)
    """
    if _LGBM_MODEL is None or _FEATURE_COLS is None:
        return None, None, None

    try:
        scenarios = []
        if toss_winner:
            scenarios = [(toss_winner, toss_decision or "bat")]
        else:
            # Pre-toss: average over both teams winning toss (bat/bowl neutralized)
            scenarios = [(team1, "bat"), (team2, "bowl")]

        contribs_list = []
        base_logits = []

        for tw_s, td_s in scenarios:
            fm = _build_feature_row(team1, team2, fmt, venue, tw_s, td_s)
            row = [fm.get(c, 0) for c in _FEATURE_COLS]
            X_df = pd.DataFrame([row], columns=_FEATURE_COLS)

            c = _LGBM_MODEL.predict(X_df, pred_contrib=True)[0]
            contribs_list.append(c[:-1])
            base_logits.append(float(c[-1]))

        avg_contrib = sum(contribs_list) / len(contribs_list)
        base_logit = sum(base_logits) / len(base_logits)

        # Map back to feature names
        feat_shap = {}
        for idx, col in enumerate(_FEATURE_COLS):
            feat_shap[col] = float(avg_contrib[idx])

        # Pre-toss: toss features ko neutral karo taake toss ho jaane se pehle bias na ho
        if not toss_winner:
            for tc in ["toss_winner", "toss_decision", "toss_win_team1", "toss_bat_team1"]:
                if tc in feat_shap:
                    feat_shap[tc] = 0.0

        total_logit = base_logit + sum(feat_shap.values())
        final_prob = sigmoid(total_logit)
        return feat_shap, base_logit, final_prob
    except Exception as e:
        print("LightGBM SHAP error:", e)
        return None, None, None


# Factor groups for UI step-by-step display
FACTOR_GROUPS = [
    ("Modern Team Strength & Identity (Trained Stats)", ["team1", "team2", "team1_strength", "team2_strength", "strength_diff"]),
    ("Venue / Pitch Conditions (Trained Ground Data)", ["venue", "venue_avg_score", "venue_chase_bias"]),
    ("Toss Factor", ["toss_winner", "toss_decision", "toss_win_team1", "toss_bat_team1"]),
    ("Head-to-Head (Trained Last 10)", ["h2h_team1_win_pct"]),
    ("Recent Form (Trained Last 5)", ["form_team1", "form_team2"]),
    ("Format Context", ["format"]),
]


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

    feat_shap, base_logit, final_prob = _get_lgbm_shap(
        team1, team2, fmt, venue, toss_winner, toss_decision
    )

    used_lgbm = final_prob is not None

    if used_lgbm:
        base_prob = sigmoid(base_logit)
        prob1 = round(max(2.0, min(98.0, final_prob)), 2)
        prob2 = round(100.0 - prob1, 2)

        # Build exact step-by-step cumulative probabilities from SHAP
        factors = []
        cur_logit = base_logit
        cur_prob = base_prob

        for group_name, cols in FACTOR_GROUPS:
            g_logit = sum(feat_shap.get(c, 0.0) for c in cols)
            before1 = round(cur_prob, 2)
            before2 = round(100.0 - cur_prob, 2)
            cur_logit += g_logit
            next_prob = sigmoid(cur_logit)
            after1 = round(next_prob, 2)
            after2 = round(100.0 - next_prob, 2)
            eff1 = round(after1 - before1, 2)
            eff2 = round(after2 - before2, 2)

            factors.append({
                "factor": group_name,
                "team1_before_pct": before1,
                "team2_before_pct": before2,
                "team1_effect_pct": eff1,
                "team2_effect_pct": eff2,
                "team1_after_pct": after1,
                "team2_after_pct": after2
            })
            cur_prob = next_prob

        base_probability_pct = {
            team1: round(base_prob, 2),
            team2: round(100.0 - base_prob, 2)
        }
    else:
        # Fallback heuristic (agar model load na ho)
        base_probability_pct = {team1: 50.0, team2: 50.0}
        prob1 = 50.0
        factors = []
        s1, s2 = get_strength(team1), get_strength(team2)
        delta = (s1 - s2) * 0.85
        prob1 = max(2.0, min(98.0, prob1 + delta))
        factors.append({
            "factor": "Modern Team Strength (Fallback)",
            "team1_before_pct": 50.0, "team2_before_pct": 50.0,
            "team1_effect_pct": round(delta, 2), "team2_effect_pct": round(-delta, 2),
            "team1_after_pct": round(prob1, 2), "team2_after_pct": round(100.0 - prob1, 2)
        })
        prob1 = round(prob1, 2)
        prob2 = round(100.0 - prob1, 2)

    # Score projection
    if fmt == "ODI":
        base_avg = v_data["odi_avg"]
    elif fmt == "100BALL":
        base_avg = v_data["100_avg"]
    else:
        base_avg = v_data["t20_avg"]
        venue_avg_raw, _ = get_stats_venue_raw(venue)
        if v_key != "default":
            base_avg = venue_avg_raw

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
        "model_source": "trained_lightgbm_shap" if used_lgbm else "heuristic_fallback",
        "base_probability_pct": base_probability_pct,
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

    venue_avg_raw, venue_chase_raw = get_stats_venue_raw(venue)

    if fmt == "ODI":
        par_total = v_data["odi_avg"]
    elif fmt == "100BALL":
        par_total = v_data["100_avg"]
    else:
        par_total = venue_avg_raw if v_key != "default" else v_data["t20_avg"]

    if chasing_team_strength is not None:
        str_val = chasing_team_strength
    elif batting_team and batting_team != "Batting Team":
        str_val = get_strength(batting_team)
    elif team_strength is not None:
        str_val = team_strength
    else:
        str_val = 78.0

    par_total_adj = par_total * (1.0 + (str_val - 78.0) * 0.004)
    chase_bias_centered = (venue_chase_raw - 50.0) * 0.12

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
