# Unified Cricket AI Prediction Model (Modern Cricket 2023-2026 Base)
# Supports T20, ODI, 100-ball, Men/Women, Major Leagues

TEAM_STRENGTH = {
    # Men International
    "india": 92, "australia": 90, "south africa": 87, "england": 86,
    "new zealand": 85, "pakistan": 82, "sri lanka": 78, "afghanistan": 80,
    "bangladesh": 75, "west indies": 74, "ireland": 68, "zimbabwe": 66,
    "scotland": 65, "netherlands": 64, "namibia": 62, "usa": 60, "oman": 58,
    # Women International
    "india women": 90, "australia women": 94, "england women": 86,
    "south africa women": 82, "new zealand women": 80, "pakistan women": 75,
    "west indies women": 72, "sri lanka women": 70, "bangladesh women": 66,
    # Major Franchises (IPL, BBL, PSL, etc.)
    "mumbai indians": 88, "chennai super kings": 87, "royal challengers bengaluru": 86,
    "kolkata knight riders": 85, "rajasthan royals": 84, "sunrisers hyderabad": 84,
    "gujarat titans": 83, "delhi capitals": 80, "punjab kings": 78, "lucknow super giants": 81,
    "sydney sixers": 84, "perth scorchers": 85, "melbourne stars": 81,
    "brisbane heat": 86, "hobart hurricanes": 82, "adelaide strikers": 80,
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
    "wankhede": {"t20_avg": 180, "odi_avg": 295, "100_avg": 145, "chase_bias": 2.0, "pitch": "flat/high scoring"},
    "chinnaswamy": {"t20_avg": 190, "odi_avg": 305, "100_avg": 150, "chase_bias": 3.0, "pitch": "very flat"},
    "eden gardens": {"t20_avg": 170, "odi_avg": 280, "100_avg": 136, "chase_bias": 1.0, "pitch": "balanced"},
    "lords": {"t20_avg": 160, "odi_avg": 275, "100_avg": 130, "chase_bias": -1.0, "pitch": "seam/swing"},
    "default": {"t20_avg": 165, "odi_avg": 280, "100_avg": 134, "chase_bias": 0.0, "pitch": "balanced"},
}


def norm(name):
    return str(name or "").strip().lower()


def get_strength(team):
    t = norm(team)
    if not t:
        return 72.0
    if t in TEAM_STRENGTH:
        return float(TEAM_STRENGTH[t])
    # Exact women check pehle, phir longest key match
    keys = sorted(TEAM_STRENGTH.keys(), key=len, reverse=True)
    if "women" in t:
        for k in keys:
            if "women" in k and (k in t or t in k):
                return float(TEAM_STRENGTH[k])
    for k in keys:
        if "women" not in k and (k in t or t in k):
            return float(TEAM_STRENGTH[k])
    return 72.0


def get_venue(venue):
    v = norm(venue)
    keys = sorted(VENUES.keys(), key=len, reverse=True)
    for k in keys:
        if k != "default" and (k in v or v in k):
            return k, VENUES[k]
    return "default", VENUES["default"]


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
    # Cricket notation: .1 to .5 -> balls (max 5)
    if extra >= balls_per_over:
        extra = balls_per_over - 1
    return full * balls_per_over + extra


def balls_to_overs_str(balls, balls_per_over):
    ov = balls // balls_per_over
    rem = balls % balls_per_over
    return f"{ov}.{rem}" if rem else f"{ov}"


def curve_fractions(fmt):
    """Cumulative fraction of total score at checkpoints."""
    if fmt == "ODI":
        # Checkpoints: 10, 20, 30, 35, 40, 50
        return {10: 0.21, 20: 0.40, 30: 0.57, 35: 0.66, 40: 0.76, 50: 1.00}
    if fmt == "100BALL":
        # Checkpoints in balls: 25, 50, 75, 100
        return {25: 0.24, 50: 0.47, 75: 0.72, 100: 1.00}
    # T20: 6, 10, 15, 20 overs
    return {6: 0.29, 10: 0.47, 15: 0.71, 20: 1.00}


def calculate_prediction(
    team1: str,
    team2: str,
    format_type: str = "T20",
    venue: str = "default",
    toss_winner: str = None,
    toss_decision: str = None,
    h2h_team1_wins: int = 5,
    h2h_total: int = 10,
    form_team1_wins: int = 3,
    form_team2_wins: int = 2
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue)

    s1 = get_strength(team1)
    s2 = get_strength(team2)

    t1_n, t2_n = norm(team1), norm(team2)

    factors = []
    prob1 = 50.0

    # 1. Strength factor
    strength_eff = (s1 - s2) * 0.85
    strength_eff = max(-25.0, min(25.0, strength_eff))
    prob1 += strength_eff
    factors.append({
        "factor": "Modern Team Strength (2023-2026)",
        "team1_effect_pct": round(strength_eff, 2),
        "team2_effect_pct": round(-strength_eff, 2)
    })

    # 2. Venue/Chase factor
    # chase_bias > 0 => chasing team gets advantage; < 0 => defending/first-bat gets advantage
    venue_eff_t1 = 0.0
    tw = norm(toss_winner)
    td = norm(toss_decision)
    chasing_team = None

    if tw and td:
        is_bowl = any(w in td for w in ["bowl", "field", "chase"])
        is_bat = any(w in td for w in ["bat", "defend"])
        if is_bowl:
            chasing_team = 1 if (tw in t1_n or t1_n in tw) else (2 if (tw in t2_n or t2_n in tw) else None)
        elif is_bat:
            chasing_team = 2 if (tw in t1_n or t1_n in tw) else (1 if (tw in t2_n or t2_n in tw) else None)

    chase_adv = v_data["chase_bias"] * 0.6  # scale to ~ +/- 3%
    if chasing_team == 1:
        venue_eff_t1 = chase_adv
    elif chasing_team == 2:
        venue_eff_t1 = -chase_adv
    else:
        # No toss decision: neutral pitch effect
        venue_eff_t1 = 0.0

    prob1 += venue_eff_t1
    factors.append({
        "factor": f"Venue/Pitch ({v_key}: {v_data['pitch']})",
        "team1_effect_pct": round(venue_eff_t1, 2),
        "team2_effect_pct": round(-venue_eff_t1, 2)
    })

    # 3. Toss factor (winning toss gives small edge)
    toss_eff_t1 = 0.0
    if tw:
        if tw in t1_n or t1_n in tw:
            toss_eff_t1 = 1.5
        elif tw in t2_n or t2_n in tw:
            toss_eff_t1 = -1.5
    prob1 += toss_eff_t1
    factors.append({
        "factor": f"Toss Factor ({toss_winner or 'N/A'} chose {toss_decision or 'N/A'})",
        "team1_effect_pct": round(toss_eff_t1, 2),
        "team2_effect_pct": round(-toss_eff_t1, 2)
    })

    # 4. Head-to-Head
    h2h_ratio = (h2h_team1_wins / h2h_total) if h2h_total > 0 else 0.5
    h2h_eff = (h2h_ratio - 0.5) * 14.0
    prob1 += h2h_eff
    factors.append({
        "factor": f"Head-to-Head (Last {h2h_total})",
        "team1_effect_pct": round(h2h_eff, 2),
        "team2_effect_pct": round(-h2h_eff, 2)
    })

    # 5. Recent Form
    total_form = form_team1_wins + form_team2_wins
    form_ratio = (form_team1_wins / total_form) if total_form > 0 else 0.5
    form_eff = (form_ratio - 0.5) * 10.0
    prob1 += form_eff
    factors.append({
        "factor": "Recent Form (Last 5 matches)",
        "team1_effect_pct": round(form_eff, 2),
        "team2_effect_pct": round(-form_eff, 2)
    })

    prob1 = max(2.0, min(98.0, prob1))
    prob2 = 100.0 - prob1

    # Score projection: average of both teams' batting strength relative to 78 baseline
    if fmt == "ODI":
        base_avg = v_data["odi_avg"]
    elif fmt == "100BALL":
        base_avg = v_data["100_avg"]
    else:
        base_avg = v_data["t20_avg"]

    avg_strength = (s1 + s2) / 2.0
    projected_total = int(round(base_avg + (avg_strength - 78.0) * 0.75))

    fracs = curve_fractions(fmt)
    progression = {}
    for cp, frac in fracs.items():
        if fmt == "100BALL":
            progression[f"{cp} balls"] = int(round(projected_total * frac))
        else:
            progression[f"{cp} overs"] = int(round(projected_total * frac))
    # Ensure final matches exactly
    if fmt == "100BALL":
        progression["100 balls"] = projected_total
    else:
        progression[f"{max_overs} overs"] = projected_total

    return {
        "match": f"{team1} vs {team2} ({fmt}) @ {venue}",
        "win_probability_pct": {
            team1: round(prob1, 2),
            team2: round(prob2, 2)
        },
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
    team_strength: float = 80,
    venue: str = "default",
    target: int = None,
    current_balls: int = None
):
    fmt, max_overs, max_balls, bpo = format_info(format_type)
    v_key, v_data = get_venue(venue)

    if current_balls is not None:
        balls_bowled = int(current_balls)
    else:
        if fmt == "100BALL":
            # 100-ball: allow overs as 5-ball overs (0-20) or balls if >20
            balls_bowled = int(round(current_overs * 5))
        else:
            balls_bowled = overs_to_balls(current_overs, bpo)

    balls_bowled = max(1, min(max_balls, balls_bowled))
    balls_left = max(1, max_balls - balls_bowled)
    wickets_left = max(1, 10 - current_wickets)

    # Baseline par score from venue
    if fmt == "ODI":
        par_total = v_data["odi_avg"]
    elif fmt == "100BALL":
        par_total = v_data["100_avg"]
    else:
        par_total = v_data["t20_avg"]

    # Adjust par by team strength
    par_total_adj = par_total * (1.0 + (team_strength - 78.0) * 0.004)

    # Expected total remaining from baseline & wickets
    crr = (current_runs / balls_bowled) * bpo if balls_bowled > 0 else 0.0
    base_rr = (par_total_adj / max_overs) * bpo if fmt != "100BALL" else (par_total_adj / max_balls)
    # Blend current run rate with venue baseline (more current rate as match progresses)
    progress = balls_bowled / max_balls
    blend = 0.35 + 0.45 * progress  # 35%..80% weight to current run rate
    expected_rr_per_ball = ((crr * blend) + (base_rr / bpo * (1 - blend))) / bpo

    # Death overs surge if wickets in hand
    death_start = 0.75  # last 25% balls
    wicket_factor = 0.75 + (wickets_left / 10.0) * 0.35  # 0.785 (1 wkt left) to 1.10 (10 left)
    # Cap realistic max run rate
    remaining_runs_est = balls_left * expected_rr_per_ball * wicket_factor

    # If in death overs and wickets left >= 5, small surge
    if progress > death_start and wickets_left >= 5:
        remaining_runs_est *= 1.10

    final_projected = int(round(current_runs + remaining_runs_est))

    # Build checkpoint forecasts consistent with final_projected
    fracs = curve_fractions(fmt)
    forecasts = {}
    if fmt == "100BALL":
        checkpoints = [(25, "25 balls"), (50, "50 balls"), (75, "75 balls"), (100, "100 balls")]
        for cp_balls, label in checkpoints:
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / balls_left
                est = int(round(current_runs + remaining_runs_est * rem_frac))
                forecasts[label] = est
        if balls_bowled < 100:
            forecasts["100 balls"] = final_projected
    else:
        for ov in (10, 20, 30, 35, 40, 50) if fmt == "ODI" else (6, 10, 15, 20):
            cp_balls = ov * bpo
            if cp_balls > balls_bowled:
                rem_frac = (cp_balls - balls_bowled) / balls_left
                est = int(round(current_runs + remaining_runs_est * rem_frac))
                forecasts[f"{ov} overs"] = est
        if balls_bowled < max_balls:
            forecasts[f"{max_overs} overs"] = final_projected

    result = {
        "format": fmt,
        "current_state": f"{current_runs}/{current_wickets} in {balls_to_overs_str(balls_bowled, bpo)} overs",
        "projected_final_score": final_projected,
        "updated_forecasts": forecasts
    }

    if target is not None:
        runs_needed = max(0, target - current_runs + 1)
        req_rate = (runs_needed / balls_left) * bpo if balls_left > 0 else 99.0

        # Chase win probability model
        par_at_end = par_total_adj
        # Effective target ratio vs par
        diff_needed = runs_needed - (base_rr / bpo * balls_left)
        # Higher req_rate and fewer wickets => lower chase chance
        z = 0.35 - (req_rate - (par_total_adj / max_overs)) * 0.28 + (wickets_left - 5) * 0.22
        # Sigmoid to percentage
        import math
        chase_pct = 100.0 / (1.0 + math.exp(-z))
        if runs_needed <= 0:
            chase_pct = 99.5
        chase_pct = max(2.0, min(98.0, chase_pct))

        result["chase_target"] = target
        result["runs_needed"] = runs_needed
        result["required_run_rate"] = round(req_rate, 2)
        result["chasing_team_win_pct"] = round(chase_pct, 2)
        result["defending_team_win_pct"] = round(100.0 - chase_pct, 2)

    return result
