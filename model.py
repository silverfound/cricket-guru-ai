# Unified Cricket AI Prediction Model (Modern Cricket 2023-2026 Base)

# 2023-2026 era team strength ratings (0-100 scale)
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
    # Major Franchises
    "mumbai indians": 88, "chennai super kings": 87, "royal challengers bengaluru": 86,
    "kolkata knight riders": 85, "rajasthan royals": 84, "sunrisers hyderabad": 84,
    "gujarat titans": 83, "delhi capitals": 80, "punjab kings": 78, "lucknow super giants": 81,
    "sydney sixers": 84, "perth scorchers": 85, "melbourne stars": 81,
    "brisbane heat": 86, "hobart hurricanes": 82, "adelaide strikers": 80,
    "lahore qalandars": 82, "multan sultans": 84, "islamabad united": 83,
    "karachi kings": 79, "peshawar zalmi": 81, "quetta gladiators": 78,
}

# Venue profiles (first_bat_avg, chase_win_bias, pitch_type)
VENUES = {
    "sharjah": {"t20_avg": 165, "odi_avg": 280, "chase_bias": 6.0, "pitch": "flat/dew"},
    "dubai": {"t20_avg": 155, "odi_avg": 265, "chase_bias": 4.0, "pitch": "slow/flat"},
    "abu dhabi": {"t20_avg": 160, "odi_avg": 270, "chase_bias": 3.0, "pitch": "flat"},
    "gaba": {"t20_avg": 175, "odi_avg": 295, "chase_bias": -5.0, "pitch": "bouncy/pace"},
    "perth": {"t20_avg": 170, "odi_avg": 290, "chase_bias": -2.0, "pitch": "fast/bouncy"},
    "mcg": {"t20_avg": 165, "odi_avg": 285, "chase_bias": 1.0, "pitch": "large ground"},
    "wankhede": {"t20_avg": 180, "odi_avg": 295, "chase_bias": 2.0, "pitch": "flat/high scoring"},
    "chinnaswamy": {"t20_avg": 190, "odi_avg": 305, "chase_bias": 3.0, "pitch": "very flat"},
    "eden gardens": {"t20_avg": 170, "odi_avg": 280, "chase_bias": 1.0, "pitch": "balanced"},
    "lords": {"t20_avg": 160, "odi_avg": 275, "chase_bias": -1.0, "pitch": "seam/swing"},
    "default": {"t20_avg": 165, "odi_avg": 280, "chase_bias": 0.0, "pitch": "balanced"},
}

def norm(name):
    return (name or "").strip().lower()

def get_strength(team):
    t = norm(team)
    if t in TEAM_STRENGTH:
        return TEAM_STRENGTH[t]
    # partial match
    for k, v in TEAM_STRENGTH.items():
        if k in t or t in k:
            return v
    return 72  # default average

def get_venue(venue):
    v = norm(venue)
    for k, val in VENUES.items():
        if k in v:
            return k, val
    return "default", VENUES["default"]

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
    fmt = (format_type or "T20").upper()
    v_key, v_data = get_venue(venue)

    s1 = get_strength(team1)
    s2 = get_strength(team2)

    # 1. Base win probability
    diff = s1 - s2
    base_t1 = 50.0 + (diff * 0.9)
    base_t1 = max(15.0, min(85.0, base_t1))

    factors = []
    factors.append({
        "factor": "Modern Team Strength (2023-2026)",
        "team1_effect_pct": round(base_t1 - 50.0, 2),
        "team2_effect_pct": round(50.0 - base_t1, 2)
    })

    prob1 = base_t1

    # 2. Venue factor (first bat vs chase)
    venue_effect = 0.0
    if toss_decision and "bowl" in toss_decision.lower():
        # Chasing team gets chase bias
        venue_effect = v_data["chase_bias"] * 0.5
    elif toss_decision and "bat" in toss_decision.lower():
        venue_effect = -v_data["chase_bias"] * 0.5

    # Apply venue effect to whichever team is chasing/defending
    t1_venue = 0.0
    t2_venue = 0.0
    if toss_winner:
        tw = norm(toss_winner)
        t1 = norm(team1)
        t2 = norm(team2)
        if tw in t1 or t1 in tw:
            # Team1 won toss
            if toss_decision and "bowl" in toss_decision.lower():
                t1_venue = venue_effect
            elif toss_decision and "bat" in toss_decision.lower():
                t1_venue = -venue_effect
        elif tw in t2 or t2 in tw:
            if toss_decision and "bowl" in toss_decision.lower():
                t2_venue = venue_effect
            elif toss_decision and "bat" in toss_decision.lower():
                t2_venue = -venue_effect
    else:
        # Generic pitch chase bias
        t1_venue = v_data["chase_bias"] * 0.3

    prob1 += (t1_venue - t2_venue)
    factors.append({
        "factor": f"Venue/Pitch ({v_key}: {v_data['pitch']})",
        "team1_effect_pct": round(t1_venue, 2),
        "team2_effect_pct": round(-t2_venue, 2)
    })

    # 3. Toss factor
    toss_effect_t1 = 0.0
    if toss_winner:
        tw = norm(toss_winner)
        t1 = norm(team1)
        if tw in t1 or t1 in tw:
            toss_effect_t1 = 2.0 if fmt in ["T20", "ODI"] else 1.0
        else:
            toss_effect_t1 = -2.0 if fmt in ["T20", "ODI"] else -1.0
    prob1 += toss_effect_t1
    factors.append({
        "factor": f"Toss Factor ({toss_winner or 'Not decided'} chose {toss_decision or 'N/A'})",
        "team1_effect_pct": round(toss_effect_t1, 2),
        "team2_effect_pct": round(-toss_effect_t1, 2)
    })

    # 4. Head-to-Head (last 10)
    h2h_ratio = (h2h_team1_wins / h2h_total) if h2h_total > 0 else 0.5
    h2h_effect = (h2h_ratio - 0.5) * 16.0
    prob1 += h2h_effect
    factors.append({
        "factor": f"Head-to-Head (Last {h2h_total})",
        "team1_effect_pct": round(h2h_effect, 2),
        "team2_effect_pct": round(-h2h_effect, 2)
    })

    # 5. Recent Form (last 5)
    total_form = form_team1_wins + form_team2_wins
    form_ratio = (form_team1_wins / total_form) if total_form > 0 else 0.5
    form_effect = (form_ratio - 0.5) * 12.0
    prob1 += form_effect
    factors.append({
        "factor": "Recent Form (Last 5 matches)",
        "team1_effect_pct": round(form_effect, 2),
        "team2_effect_pct": round(-form_effect, 2)
    })

    prob1 = max(1.0, min(99.0, prob1))
    prob2 = 100.0 - prob1

    # Base score projection
    if fmt in ["ODI", "50"]:
        base_avg = v_data["odi_avg"]
        milestones = [10, 20, 30, 35, 40, 50]
    elif fmt in ["100", "100BALL", "THE HUNDRED"]:
        base_avg = 135
        milestones = ["25 balls", "50 balls", "75 balls", "100 balls"]
    else:
        base_avg = v_data["t20_avg"]
        milestones = [6, 10, 15, 20]

    # Adjust base average by batting team strength
    bat_adj = (s1 - 75) * 0.8 if prob1 >= prob2 else (s2 - 75) * 0.8
    projected_total = round(base_avg + bat_adj)

    progression = {}
    if fmt in ["ODI", "50"]:
        for ov in milestones:
            frac = ov / 50.0
            progression[f"{ov} overs"] = round(projected_total * (frac ** 0.92))
    elif fmt in ["100", "100BALL", "THE HUNDRED"]:
        for idx, label in enumerate(milestones):
            frac = (idx + 1) / 4.0
            progression[label] = round(projected_total * (frac ** 0.92))
    else:
        for ov in milestones:
            frac = ov / 20.0
            progression[f"{ov} overs"] = round(projected_total * (frac ** 0.90))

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
    format_type: str,
    current_overs: float,
    current_runs: int,
    current_wickets: int,
    team_strength: float = 80,
    venue: str = "default",
    target: int = None
):
    fmt = (format_type or "T20").upper()
    _, v_data = get_venue(venue)
    max_overs = 50 if fmt in ["ODI", "50"] else 20
    max_balls = 100 if fmt in ["100", "100BALL"] else int(max_overs * 6)

    if fmt in ["100", "100BALL"]:
        balls_bowled = int(current_overs * 100) if current_overs <= 100 else current_overs * 5
    else:
        balls_bowled = int(current_overs * 6)

    balls_left = max(1, max_balls - balls_bowled)
    wickets_left = max(1, 10 - current_wickets)

    # Current run rate
    crr = (current_runs / balls_bowled * 6) if balls_bowled > 0 else 0
    # Expected surge based on wickets in hand and team strength
    strength_factor = 1.0 + ((team_strength - 75) * 0.008)
    wicket_factor = 0.85 + (wickets_left * 0.04)
    projected_extra = (balls_left / 6.0) * (crr * 0.9 + 1.5) * strength_factor * wicket_factor
    final_projected = int(round(current_runs + projected_extra))

    # Milestones
    forecasts = {}
    if fmt in ["ODI", "50"]:
        checkpoints = [10, 20, 30, 35, 40, 50]
        for ov in checkpoints:
            if ov > current_overs:
                rem_balls = (ov * 6) - balls_bowled
                rem_overs = rem_balls / 6.0
                add = rem_overs * ((current_runs / max(1, current_overs)) * 0.95 + 1.2) * strength_factor * wicket_factor
                forecasts[f"{ov} overs"] = int(round(current_runs + add))
    else:
        checkpoints = [6, 10, 15, 20]
        for ov in checkpoints:
            if ov > current_overs:
                rem_balls = (ov * 6) - balls_bowled
                rem_overs = rem_balls / 6.0
                add = rem_overs * ((current_runs / max(1, current_overs)) * 0.95 + 1.8) * strength_factor * wicket_factor
                forecasts[f"{ov} overs"] = int(round(current_runs + add))

    result = {
        "format": fmt,
        "current_state": f"{current_runs}/{current_wickets} in {current_overs} overs",
        "projected_final_score": final_projected,
        "updated_forecasts": forecasts
    }

    if target is not None:
        runs_needed = max(0, target - current_runs + 1)
        req_rate = (runs_needed / balls_left) * 6 if balls_left > 0 else 99
        # Chase win probability approximation
        if runs_needed <= 0:
            chase_pct = 99.5
        elif req_rate > 18:
            chase_pct = 8.0
        elif req_rate > 14:
            chase_pct = 22.0
        elif req_rate > 11:
            chase_pct = 40.0
        elif req_rate > 8.5:
            chase_pct = 60.0
        else:
            chase_pct = 80.0
        chase_pct = max(2.0, min(98.0, chase_pct + (wickets_left - 5) * 3.0))
        result["chase_target"] = target
        result["runs_needed"] = runs_needed
        result["required_run_rate"] = round(req_rate, 2)
        result["chasing_team_win_pct"] = round(chase_pct, 2)
        result["defending_team_win_pct"] = round(100.0 - chase_pct, 2)

    return result
