# Unified Cricket AI Prediction Engine (Production Ready)
# Separate 1st/2nd innings forecast + 0-over chase start + realistic chase win%

import math
import os
import json
import pickle
import pandas as pd

MODEL_DIR = "models"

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
    "default": {"t20_avg": 165, "odi_avg": 280, "100_avg": 135, "chase_bias": 0.0, "pitch": "balanced"},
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


def clean_venue_name(venue):
    raw = str(venue or "default")
    part = raw.split(",")[0].strip()
    return norm(part if len(part) >= 3 else raw)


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
                _TEAM_KEYS.append(norm(k))

            for fmt, d in (_STATS.get("team_strength_by_format") or {}).items():
                for k, v in d.items():
                    _STATS_LOWER[("strength_fmt", fmt.upper(), norm(k))] = float(v)

            for k, v in (_STATS.get("venue_stats") or {}).items():
                _STATS_LOWER[("venue", norm(k))] = v
                _VENUE_KEYS.append(norm(k))

            for k, v in (_STATS.get("team_venue_stats") or {}).items():
                _STATS_LOWER[("team_venue", norm(k))] = v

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
    q_first = norm(q.split(",")[0])
    if q_first in keys:
        return q_first
    for k in keys:
        if k and (k in q or q in k or (len(q_first) > 3 and (k in q_first or q_first in k))):
            return k
    return None


def _match_team_key(team):
    t = norm(team)
    if not t:
        return t
    if ("strength", t) in _STATS_LOWER:
        return t
    if t in _TEAM_KEYS:
        return t
    for suffix in [" women", " w"]:
        if t.endswith(suffix):
            base = t[:-len(suffix)].strip()
            for k in _TEAM_KEYS:
                if norm(k).startswith(base):
                    return k
    return _match_key(t, _TEAM_KEYS) or t


def _fallback_strength(team):
    t = norm(team)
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
    return 78.0


def get_strength_ratio(team, fmt=None):
    mk = _match_team_key(team)
    f = (fmt or "").upper()
    if mk and f and ("strength_fmt", f, mk) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength_fmt", f, mk)])
    if mk and ("strength", mk) in _STATS_LOWER:
        return float(_STATS_LOWER[("strength", mk)])
    return max(0.15, min(0.85, 0.5 + (_fallback_strength(team) - 78.0) / 100.0))


def get_strength(team, fmt=None):
    mk = _match_team_key(team)
    f = (fmt or "").upper()
    ratio = None
    if mk and f and ("strength_fmt", f, mk) in _STATS_LOWER:
        ratio = float(_STATS_LOWER[("strength_fmt", f, mk)])
    elif mk and ("strength", mk) in _STATS_LOWER:
        ratio = float(_STATS_LOWER[("strength", mk)])

    if ratio is not None:
        return max(58.0, min(96.0, 78.0 + (ratio - 0.50) * 80.0))
    return _fallback_strength(team)


def get_team_venue_pct(team, venue):
    t = _match_team_key(team)
    v = _match_key(clean_venue_name(venue), _VENUE_KEYS) or clean_venue_name(venue)
    key = f"{t}||{v}"
    if ("team_venue", key) in _STATS_LOWER:
        d = _STATS_LOWER[("team_venue", key)]
        if d.get("total", 0) >= 2:
            return float(d.get("win_pct", 0.5))
    return 0.5


def get_venue(venue, fmt=None):
    f = (fmt or "T20").upper()
    cv = clean_venue_name(venue)
    mk = _match_key(cv, _VENUE_KEYS)
    if mk and ("venue", mk) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", mk)]
        avg_all = float(vs.get("avg_score", 165.0))
        chase_all = float(vs.get("chase_bias", 50.0))
        by_fmt = vs.get("by_format") or {}
        fobj = by_fmt.get(f)
        if fobj and fobj.get("total", 0) >= 10:
            avg_used = float(fobj.get("avg_score", avg_all))
            chase_used = float(fobj.get("chase_bias", chase_all))
        else:
            avg_used = avg_all
            chase_used = chase_all

        return mk, {
            "t20_avg": avg_used if f == "T20" else avg_all,
            "odi_avg": avg_used if f == "ODI" else avg_all * 1.65,
            "100_avg": avg_used if f == "100BALL" else avg_all * 0.82,
            "chase_bias": (chase_used - 50.0) * 0.2,
            "pitch": f"cricsheet/format-{f}"
        }

    keys = sorted(VENUES.keys(), key=len, reverse=True)
    for k in keys:
        if k != "default" and (k in cv or cv in k):
            return k, VENUES[k]
    return "default", VENUES["default"]


def _venue_base_avg(venue, fmt):
    defaults = {"ODI": 280.0, "100BALL": 135.0, "T20": 165.0}
    default_avg = defaults.get(fmt, 165.0)
    cv = clean_venue_name(venue)
    mk = _match_key(cv, _VENUE_KEYS)

    if mk and ("venue", mk) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", mk)]
        by_fmt = vs.get("by_format") or {}
        fobj = by_fmt.get(fmt)
        if fobj and fobj.get("total", 0) >= 10:
            return float(fobj.get("avg_score", default_avg))

        raw = float(vs.get("avg_score", default_avg))
        if fmt == "ODI":
            return (0.45 * raw + 0.55 * default_avg) if 200 <= raw <= 360 else default_avg
        elif fmt == "100BALL":
            return (0.45 * raw + 0.55 * default_avg) if 95 <= raw <= 180 else default_avg
        else:
            return (0.45 * raw + 0.55 * default_avg) if 125 <= raw <= 205 else default_avg

    v_key, v_data = get_venue(venue, fmt)
    if v_key != "default":
        if fmt == "ODI":
            return float(v_data.get("odi_avg", default_avg))
        elif fmt == "100BALL":
            return float(v_data.get("100_avg", default_avg))
        else:
            return float(v_data.get("t20_avg", default_avg))
    return default_avg


def get_stats_venue_raw(venue, fmt=None):
    cv = clean_venue_name(venue)
    mk = _match_key(cv, _VENUE_KEYS)
    if mk and ("venue", mk) in _STATS_LOWER:
        vs = _STATS_LOWER[("venue", mk)]
        if fmt:
            by_fmt = vs.get("by_format") or {}
            fobj = by_fmt.get(fmt.upper())
            if fobj and fobj.get("total", 0) >= 10:
                return float(fobj.get("avg_score", 165.0)), float(fobj.get("chase_bias", 50.0))
        return float(vs.get("avg_score", 165.0)), float(vs.get("chase_bias", 50.0))

    _, vd = get_venue(venue, fmt)
    f = (fmt or "T20").upper()
    if f == "ODI":
        avg = float(vd.get("odi_avg", 280.0))
    elif f == "100BALL":
        avg = float(vd.get("100_avg", 135.0))
    else:
        avg = float(vd.get("t20_avg", 165.0))
    return avg, 50.0 + float(vd.get("chase_bias", 0.0)) * 2.5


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

    m1 = _match_team_key(team1) or t1
    m2 = _match_team_key(team2) or t2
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
    mk = _match_team_key(team)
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


def logit_prob(p):
    p = max(1e-4, min(1.0 - 1e-4, float(p)))
    return math.log(p / (1.0 - p))


def get_toss_batting_teams(team1, team2, toss_winner, toss_decision):
    if not toss_winner:
        return team1, team2
    tw = norm(toss_winner)
    td = norm(toss_decision)
    t1_n, t2_n = norm(team1), norm(team2)
    winner_is_t1 = (tw in t1_n or t1_n in tw)
    winner_is_t2 = (tw in t2_n or t2_n in tw)
    is_bowl = any(w in td for w in ["bowl", "field", "chase"])
    if winner_is_t1:
        return (team2, team1) if is_bowl else (team1, team2)
    elif winner_is_t2:
        return (team1, team2) if is_bowl else (team2, team1)
    return team1, team2


def _team_specific_par_score(batting_team, bowling_team, venue, fmt):
    base_avg = _venue_base_avg(venue, fmt)
    bat_s = get_strength(batting_team, fmt)
    bowl_s = get_strength(bowling_team, fmt)
    net = (bat_s - bowl_s) * 1.2 + (bat_s - 78.0) * 0.75
    score = base_avg + net
    if fmt == "ODI":
        return max(220.0, min(365.0, score))
    elif fmt == "100BALL":
        return max(108.0, min(185.0, score))
    else:
        return max(130.0, min(225.0, score))


def _build_feature_row(team1, team2, fmt, venue, toss_winner, toss_decision):
    s1_ratio = get_strength_ratio(team1, fmt)
    s2_ratio = get_strength_ratio(team2, fmt)
    venue_avg_raw, venue_chase_raw = get_stats_venue_raw(venue, fmt)
    tv1_pct = get_team_venue_pct(team1, venue)
    tv2_pct = get_team_venue_pct(team2, venue)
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

    return {
        "team1": safe_encode("team1", team1),
        "team2": safe_encode("team2", team2),
        "venue": safe_encode("venue", clean_venue_name(venue)),
        "format": safe_encode("format", fmt),
        "toss_winner": safe_encode("toss_winner", toss_winner or team1),
        "toss_decision": safe_encode("toss_decision", td),
        "team1_strength": s1_ratio,
        "team2_strength": s2_ratio,
        "strength_diff": s1_ratio - s2_ratio,
        "venue_avg_score": venue_avg_raw,
        "venue_chase_bias": venue_chase_raw,
        "team1_venue_win_pct": tv1_pct,
        "team2_venue_win_pct": tv2_pct,
        "h2h_team1_win_pct": h2h_pct,
        "form_team1": form1_ratio,
        "form_team2": form2_ratio,
        "toss_win_team1": toss_win_team1,
        "toss_bat_team1": toss_bat_team1
    }


def _get_lgbm_shap(team1, team2, fmt, venue, toss_winner, toss_decision):
    if _LGBM_MODEL is None or _FEATURE_COLS is None:
        return None, None, None
    try:
        if toss_winner:
            scenarios = [(toss_winner, toss_decision or "bat")]
        else:
            scenarios = [(team1, "bat"), (team1, "bowl"), (team2, "bat"), (team2, "bowl")]

        contribs_list, base_logits = [], []
        for tw_s, td_s in scenarios:
            fm = _build_feature_row(team1, team2, fmt, venue, tw_s, td_s)
            row = [fm.get(c, 0) for c in _FEATURE_COLS]
            X_df = pd.DataFrame([row], columns=_FEATURE_COLS)
            c = _LGBM_MODEL.predict(X_df, pred_contrib=True)[0]
            contribs_list.append(c[:-1])
            base_logits.append(float(c[-1]))

        avg_contrib = sum(contribs_list) / len(contribs_list)
        base_logit = sum(base_logits) / len(base_logits)
        feat_shap = {col: float(avg_contrib[idx]) for idx, col in enumerate(_FEATURE_COLS)}

        if not toss_winner:
            for tc in ["toss_winner", "toss_decision", "toss_win_team1", "toss_bat_team1"]:
                if tc in feat_shap:
                    feat_shap[tc] = 0.0

        total_logit = base_logit + sum(feat_shap.values())
        return feat_shap, base_logit, sigmoid(total_logit)
    except Exception as e:
        print("LightGBM SHAP error:", e)
        return None, None, None


FACTOR_GROUPS = [
    ("Modern Team Strength & Identity (2023-2026 Weighted)", ["team1", "team2", "team1_strength", "team2_strength", "strength_diff"]),
    ("Venue / Pitch & Team-at-Venue Record", ["venue", "venue_avg_score", "venue_chase_bias", "team1_venue_win_pct", "team2_venue_win_pct"]),
    ("Toss Factor", ["toss_winner", "toss_decision", "toss_win_team1", "toss_bat_team1"]),
    ("Head-to-Head (Trained Last 10)", ["h2h_team1_win_pct"]),
    ("Recent Form (Trained Last 5)", ["form_team1", "form_team2"]),
    ("Format Context", ["format"]),
]


def calculate_prediction(
    team1: str, team2: str, format_type: str = "T20", venue: str = "default",
    toss_winner: str = None, toss_decision: str = None,
    first_innings_batting_team: str = None,
    h2h_team1_wins: int = None, h2h_total: int = None,
    form_team1_wins: int = None, form_team2_wins: int = None
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue, fmt)
    _, venue_chase_raw = get_stats_venue_raw(venue, fmt)

    t1_n, t2_n = norm(team1), norm(team2)
    tw = norm(toss_winner)
    td = norm(toss_decision)

    if first_innings_batting_team:
        if norm(first_innings_batting_team) in t1_n or t1_n in norm(first_innings_batting_team):
            batting_team, bowling_team = team1, team2
        else:
            batting_team, bowling_team = team2, team1
    elif toss_winner:
        batting_team, bowling_team = get_toss_batting_teams(team1, team2, toss_winner, toss_decision)
    else:
        batting_team, bowling_team = team1, team2

    feat_shap, base_logit, final_prob = _get_lgbm_shap(team1, team2, fmt, venue, toss_winner, toss_decision)
    used_lgbm = final_prob is not None

    toss_winner_is_t1 = tw and (tw in t1_n or t1_n in tw)
    toss_winner_is_t2 = tw and (tw in t2_n or t2_n in tw)
    toss_decision_is_bowl = any(w in td for w in ["bowl", "field", "chase"])
    toss_decision_is_bat = any(w in td for w in ["bat", "defend"])

    explicit_toss_eff_t1 = 0.0
    if tw and td:
        base_toss = 0.6 if toss_winner_is_t1 else (-0.6 if toss_winner_is_t2 else 0.0)
        venue_chase_edge = max(-1.2, min(1.2, (venue_chase_raw - 50.0) * 0.045))
        decision_edge = 0.0
        if toss_decision_is_bowl:
            decision_edge = venue_chase_edge + 0.25
        elif toss_decision_is_bat:
            decision_edge = -venue_chase_edge * 0.7 - 0.15
        if toss_winner_is_t1:
            explicit_toss_eff_t1 = base_toss + decision_edge
        elif toss_winner_is_t2:
            explicit_toss_eff_t1 = base_toss - decision_edge

    if used_lgbm:
        base_prob = sigmoid(base_logit)
        cur_logit = base_logit
        cur_prob = base_prob
        factors = []

        for idx, (group_name, cols) in enumerate(FACTOR_GROUPS):
            g_logit = sum(feat_shap.get(c, 0.0) for c in cols)
            before1 = round(cur_prob, 2)
            before2 = round(100.0 - cur_prob, 2)

            temp_logit = cur_logit + g_logit
            temp_prob = sigmoid(temp_logit)

            if idx == 2 and toss_winner and abs(temp_prob - cur_prob) < 0.15:
                temp_prob = max(2.0, min(98.0, cur_prob + explicit_toss_eff_t1))
                temp_logit = logit_prob(temp_prob / 100.0)

            after1 = round(temp_prob, 2)
            after2 = round(100.0 - temp_prob, 2)
            factors.append({
                "factor": group_name,
                "team1_before_pct": before1, "team2_before_pct": before2,
                "team1_effect_pct": round(after1 - before1, 2),
                "team2_effect_pct": round(after2 - before2, 2),
                "team1_after_pct": after1, "team2_after_pct": after2
            })
            cur_logit = temp_logit
            cur_prob = temp_prob

        prob1 = round(cur_prob, 2)
        prob2 = round(100.0 - prob1, 2)
        base_probability_pct = {team1: round(base_prob, 2), team2: round(100.0 - base_prob, 2)}
    else:
        base_probability_pct = {team1: 50.0, team2: 50.0}
        cur_prob = 50.0
        factors = []
        delta = (get_strength(team1, fmt) - get_strength(team2, fmt)) * 0.85
        before1 = round(cur_prob, 2)
        cur_prob = max(2.0, min(98.0, cur_prob + delta))
        factors.append({
            "factor": "Modern Team Strength (Fallback)",
            "team1_before_pct": before1, "team2_before_pct": round(100.0 - before1, 2),
            "team1_effect_pct": round(cur_prob - before1, 2),
            "team2_effect_pct": round(-(cur_prob - before1), 2),
            "team1_after_pct": round(cur_prob, 2),
            "team2_after_pct": round(100.0 - cur_prob, 2)
        })
        if toss_winner:
            before1 = round(cur_prob, 2)
            cur_prob = max(2.0, min(98.0, cur_prob + explicit_toss_eff_t1))
            factors.append({
                "factor": "Toss Factor",
                "team1_before_pct": before1, "team2_before_pct": round(100.0 - before1, 2),
                "team1_effect_pct": round(cur_prob - before1, 2),
                "team2_effect_pct": round(-(cur_prob - before1), 2),
                "team1_after_pct": round(cur_prob, 2),
                "team2_after_pct": round(100.0 - cur_prob, 2)
            })
        prob1 = round(cur_prob, 2)
        prob2 = round(100.0 - prob1, 2)

    batting_proj = int(round(_team_specific_par_score(batting_team, bowling_team, venue, fmt)))
    bowling_first_proj = int(round(_team_specific_par_score(bowling_team, batting_team, venue, fmt)))

    fracs = curve_fractions(fmt)
    progression = {}
    for cp, frac in fracs.items():
        if fmt == "100BALL":
            progression[f"{cp} balls"] = int(round(batting_proj * frac))
        else:
            progression[f"{cp} overs"] = int(round(batting_proj * frac))
    progression["100 balls" if fmt == "100BALL" else f"{max_overs} overs"] = batting_proj

    return {
        "match": f"{team1} vs {team2} ({fmt}) @ {venue}",
        "model_source": "trained_lightgbm_shap" if used_lgbm else "heuristic_fallback",
        "toss_applied": bool(toss_winner),
        "first_innings_batting_team": batting_team,
        "first_innings_bowling_team": bowling_team,
        "base_probability_pct": base_probability_pct,
        "win_probability_pct": {team1: prob1, team2: prob2},
        "factor_breakdown_pct": factors,
        "team_batting_projections": {
            batting_team: batting_proj,
            bowling_team: bowling_first_proj
        },
        "score_projection": {
            "for_batting_team": batting_team,
            "projected_total": batting_proj,
            "overs_forecast": progression
        }
    }


def project_from_current_state(
    format_type: str = "T20", current_overs: float = 6.0, current_runs: int = 50,
    current_wickets: int = 2, team_strength: float = None, venue: str = "default",
    target: int = None, current_balls: int = None,
    batting_team: str = "Batting Team", bowling_team: str = "Bowling Team",
    chasing_team_strength: float = None
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue, fmt)

    if current_balls is not None:
        balls_bowled = int(current_balls)
    else:
        if fmt == "100BALL":
            balls_bowled = int(round(current_overs * 5))
        else:
            balls_bowled = overs_to_balls(current_overs, bpo)

    balls_bowled = max(0, min(max_balls, balls_bowled))
    balls_left = max(0, max_balls - balls_bowled)
    wickets_left = max(0, 10 - current_wickets)

    bat_s = get_strength(batting_team, fmt) if batting_team and batting_team != "Batting Team" else (chasing_team_strength or team_strength or 78.0)
    bowl_s = get_strength(bowling_team, fmt) if bowling_team and bowling_team != "Bowling Team" else 78.0

    par_total = _team_specific_par_score(batting_team, bowling_team, venue, fmt)
    _, venue_chase_raw = get_stats_venue_raw(venue, fmt)
    chase_bias_centered = max(-1.2, min(1.2, (venue_chase_raw - 50.0) * 0.04))

    crr = (current_runs / balls_bowled) * bpo if balls_bowled > 0 else 0.0

    # ---------------- 2ND INNINGS CHASE MODE ----------------
    if target is not None:
        runs_needed = max(0, target - current_runs)
        if balls_left == 0:
            req_rate = 99.0 if runs_needed > 0 else 0.0
        else:
            req_rate = (runs_needed / balls_left) * bpo

        par_rate = (par_total / max_overs) if fmt != "100BALL" else (par_total / max_balls * bpo)
        rate_diff = req_rate - par_rate

        if runs_needed <= 0:
            chase_pct = 99.5
        elif balls_left == 0:
            chase_pct = 0.5
        else:
            z = (
                -0.85 * rate_diff
                + 0.18 * (wickets_left - 5.0)
                + 0.040 * (bat_s - bowl_s)
                + chase_bias_centered * 0.5
                + 0.05
            )
            if target > par_total:
                excess = target - par_total
                z -= 0.35 * (excess / max_overs)
            if req_rate <= 4.5 and wickets_left >= 5:
                z += 1.6
            elif req_rate <= 6.0 and wickets_left >= 6:
                z += 0.7
            elif req_rate >= 15.0:
                z -= 1.5
            elif req_rate >= 20.0:
                z -= 2.0
            chase_pct = sigmoid(z)
        chase_pct = max(0.5, min(99.5, chase_pct))

        forecasts = {}
        if balls_bowled == 0:
            expected_total = _team_specific_par_score(batting_team, bowling_team, venue, fmt)
            fracs = curve_fractions(fmt)
            for cp, frac in fracs.items():
                if fmt == "100BALL":
                    forecasts[f"{cp} balls"] = int(round(expected_total * frac))
                else:
                    forecasts[f"{cp} overs"] = int(round(expected_total * frac))
            if fmt == "100BALL":
                forecasts["100 balls"] = int(round(expected_total))
            else:
                forecasts[f"{max_overs} overs"] = int(round(expected_total))
        else:
            expected_rr = max(3.0, min(15.0, (crr * 0.35 + min(req_rate, 16.0) * 0.65)))
            wicket_factor = 0.75 + (wickets_left / 10.0) * 0.35
            if fmt == "100BALL":
                checkpoints = [(25, "25 balls"), (50, "50 balls"), (75, "75 balls"), (100, "100 balls")]
                for cp_balls, label in checkpoints:
                    if cp_balls > balls_bowled:
                        rem_overs_equiv = (cp_balls - balls_bowled) / 5.0
                        add = rem_overs_equiv * expected_rr * wicket_factor
                        forecasts[label] = int(round(current_runs + add))
            else:
                ov_list = (10, 20, 30, 35, 40, 50) if fmt == "ODI" else (6, 10, 15, 20)
                for ov in ov_list:
                    cp_balls = ov * bpo
                    if cp_balls > balls_bowled:
                        rem_overs_equiv = (cp_balls - balls_bowled) / float(bpo)
                        add = rem_overs_equiv * expected_rr * wicket_factor
                        forecasts[f"{ov} overs"] = int(round(current_runs + add))

        return {
            "format": fmt, "mode": "chase",
            "current_state": f"{current_runs}/{current_wickets} in {balls_to_overs_str(balls_bowled, bpo)} overs",
            "venue": v_key,
            "chase_target": target,
            "runs_needed": runs_needed,
            "balls_left": balls_left,
            "required_run_rate": round(req_rate, 2),
            "par_run_rate": round(par_rate, 2),
            "updated_forecasts": forecasts,
            "win_probability_pct": {
                batting_team: round(chase_pct, 2),
                bowling_team: round(100.0 - chase_pct, 2)
            }
        }

    # ---------------- 1ST INNINGS LIVE MODE ----------------
    if balls_bowled == 0:
        expected_total = _team_specific_par_score(batting_team, bowling_team, venue, fmt)
        fracs = curve_fractions(fmt)
        forecasts = {}
        for cp, frac in fracs.items():
            if fmt == "100BALL":
                forecasts[f"{cp} balls"] = int(round(expected_total * frac))
            else:
                forecasts[f"{cp} overs"] = int(round(expected_total * frac))
        if fmt == "100BALL":
            forecasts["100 balls"] = int(round(expected_total))
        else:
            forecasts[f"{max_overs} overs"] = int(round(expected_total))

        z_first = ((bat_s - bowl_s) * 0.02) + 0.10
        bat_win_pct = max(3.0, min(97.0, sigmoid(z_first)))

        return {
            "format": fmt, "mode": "first_innings",
            "current_state": f"0/0 in 0 overs",
            "venue": v_key,
            "par_score": int(round(par_total)),
            "projected_final_score": int(round(expected_total)),
            "updated_forecasts": forecasts,
            "win_probability_pct": {
                batting_team: round(bat_win_pct, 2),
                bowling_team: round(100.0 - bat_win_pct, 2)
            }
        }

    base_rr_per_over = (par_total / max_overs) if fmt != "100BALL" else (par_total / max_balls * bpo)
    progress = balls_bowled / max_balls
    blend = 0.30 + 0.50 * progress
    expected_rr_per_over = (crr * blend) + (base_rr_per_over * (1.0 - blend))

    death_start = 0.75
    wicket_factor = 0.72 + (wickets_left / 10.0) * 0.38
    remaining_overs_equiv = (balls_left / bpo) if fmt != "100BALL" else (balls_left / 5.0)
    remaining_runs_est = remaining_overs_equiv * expected_rr_per_over * wicket_factor

    if progress > death_start and wickets_left >= 5:
        remaining_runs_est *= 1.08

    final_projected = int(round(current_runs + remaining_runs_est))

    opp_par = _team_specific_par_score(bowling_team, batting_team, venue, fmt)
    diff_vs_opp_par = final_projected - opp_par
    rr_edge = crr - base_rr_per_over

    z_first = (
        (diff_vs_opp_par / 15.0)
        + (rr_edge * 0.22)
        + ((wickets_left - 5.0) * 0.16)
        + ((bat_s - bowl_s) * 0.02)
        - (chase_bias_centered * 0.4)
        + 0.10
    )
    if balls_left == 0:
        z_first = (diff_vs_opp_par / 8.0) + 0.15
    bat_win_pct = sigmoid(z_first)
    bat_win_pct = max(3.0, min(97.0, bat_win_pct))

    forecasts = {}
    if fmt == "100BALL":
        for cp_balls, label in [(25, "25 balls"), (50, "50 balls"), (75, "75 balls"), (100, "100 balls")]:
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / max(1, balls_left)
                forecasts[label] = int(round(current_runs + remaining_runs_est * rem_frac))
        if balls_bowled < 100:
            forecasts["100 balls"] = final_projected
    else:
        ov_list = (10, 20, 30, 35, 40, 50) if fmt == "ODI" else (6, 10, 15, 20)
        for ov in ov_list:
            cp_balls = ov * bpo
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / max(1, balls_left)
                forecasts[f"{ov} overs"] = int(round(current_runs + remaining_runs_est * rem_frac))
        if balls_bowled < max_balls:
            forecasts[f"{max_overs} overs"] = final_projected

    return {
        "format": fmt, "mode": "first_innings",
        "current_state": f"{current_runs}/{current_wickets} in {balls_to_overs_str(balls_bowled, bpo)} overs",
        "venue": v_key,
        "par_score": int(round(opp_par)),
        "projected_final_score": final_projected,
        "updated_forecasts": forecasts,
        "win_probability_pct": {
            batting_team: round(bat_win_pct, 2),
            bowling_team: round(100.0 - bat_win_pct, 2)
        }
    }
