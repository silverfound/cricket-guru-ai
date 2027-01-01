import time
import json
import re
import requests
from concurrent.futures import ThreadPoolExecutor

CACHE_TTL = 600
_cache = {"timestamp": 0, "matches": [], "debug": {}}

MAJOR_LEAGUES = [
    "ipl", "indian premier league", "wpl", "women's premier league",
    "bbl", "big bash", "wbbl", "psl", "pakistan super league",
    "cpl", "caribbean premier league", "mlc", "major league cricket",
    "the hundred", "hundred", "ilt20", "international league t20",
    "sa20", "lpl", "lanka premier league", "bpl", "bangladesh premier league",
    "t20 blast", "vitality blast", "super smash",
    "women's national cricket league", "women's super smash",
    "women's big bash", "hundred women"
]

INTL_COUNTRIES = [
    "india", "australia", "england", "pakistan", "south africa", "new zealand",
    "sri lanka", "bangladesh", "afghanistan", "west indies", "ireland", "zimbabwe",
    "scotland", "netherlands", "namibia", "usa", "united states", "oman", "nepal",
    "uae", "united arab emirates", "canada", "hong kong", "papua new guinea"
]


def norm(s):
    return str(s or "").strip().lower()


def is_intl_team(name):
    n = norm(name).replace(" women", "").strip()
    if not n:
        return False
    for c in INTL_COUNTRIES:
        if c in n or n in c:
            return True
    return False



def candidate_model_identity(team1, team2, fmt, league, title, start_date, city=""):
    """Return strict model identity without changing the match lifecycle category."""
    combined = " ".join(str(x or "") for x in (league, title, team1, team2)).casefold()
    raw_fmt = str(fmt or "").upper().replace(" ", "")
    women_markers = ("women", "woman", "female", "wpl", "wbbl", "wbb", "women's")
    gender = "female" if any(marker in combined for marker in women_markers) else "male"
    international = is_intl_team(team1) and is_intl_team(team2)
    league_match = any(marker in combined for marker in MAJOR_LEAGUES)
    if "100" in raw_fmt or "HUNDRED" in raw_fmt or "the hundred" in combined:
        model_category, model_format = "THE_HUNDRED", "100BALL"
    elif "ODI" in raw_fmt and international:
        model_category, model_format = "ODI", "ODI"
    elif "T20" in raw_fmt or "IT20" in raw_fmt:
        if league_match:
            model_category, model_format = "T20_LEAGUE", "T20"
        elif international:
            model_category, model_format = "T20I", "T20I"
        else:
            model_category, model_format = None, None
    else:
        model_category, model_format = None, None
    match_date = ""
    try:
        raw_date = str(start_date or "").strip()
        if raw_date.isdigit():
            stamp = int(raw_date)
            if stamp > 10**11:
                match_date = time.strftime("%Y-%m-%d", time.gmtime(stamp / 1000))
            elif stamp > 10**9:
                match_date = time.strftime("%Y-%m-%d", time.gmtime(stamp))
        elif raw_date:
            from datetime import datetime
            match_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        match_date = ""
    return {
        "model_category": model_category,
        "model_gender": gender,
        "model_format": model_format,
        "model_match_date": match_date,
        "competition": str(league or "").strip() or "UNMAPPED",
        "event_name": str(league or title or "").strip() or "UNMAPPED",
        "source_city": str(city or "").strip(),
    }

def is_valid_match(match):
    title = norm(match.get("title"))
    fmt = (match.get("format") or "").upper()
    league = norm(match.get("league"))
    team1 = match.get("team1", "")
    team2 = match.get("team2", "")

    if "TEST" in fmt or "test" in title:
        return False
    if any(x in title for x in ["first-class", "list a", "club", "local", "county championship", "silver league", "d3 trophy"]):
        return False

    if not any(f in fmt for f in ["T20", "ODI", "100", "IT20"]) and fmt != "":
        return False

    if any(lg in league or lg in title for lg in MAJOR_LEAGUES):
        return True

    if is_intl_team(team1) and is_intl_team(team2):
        return True

    return False


def classify_status(state, status):
    s_state = norm(state)
    s_status = norm(status)

    if any(k in s_status for k in ["won by", "match drawn", "no result", "abandoned", "tied", "final"]):
        return "finished"
    if any(k in s_state for k in ["complete", "won", "draw", "abandon", "no result", "final"]):
        return "finished"

    if "preview" in s_state or "upcoming" in s_state or "scheduled" in s_status:
        return "upcoming"

    return "live"


def extract_balanced_json(text, start_idx):
    depth = 0
    in_str = False
    esc = False
    for i in range(start_idx, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start_idx:i+1]
    return None


def _pick_latest_inngs(team_score):
    if not isinstance(team_score, dict):
        return None
    for key in ("inngs2", "inngs1"):
        if key in team_score and isinstance(team_score[key], dict):
            return team_score[key]
    return None


def extract_live_state(obj, team1, team2):
    ms = obj.get("matchScore")
    if isinstance(ms, dict):
        t1s = _pick_latest_inngs(ms.get("team1Score"))
        t2s = _pick_latest_inngs(ms.get("team2Score"))

        t1_runs = int(t1s.get("runs") or 0) if t1s else 0
        t1_wkts = int(t1s.get("wickets") or 0) if t1s else 0
        t1_ov = float(t1s.get("overs") or 0) if t1s else 0.0

        t2_runs = int(t2s.get("runs") or 0) if t2s else 0
        t2_wkts = int(t2s.get("wickets") or 0) if t2s else 0
        t2_ov = float(t2s.get("overs") or 0) if t2s else 0.0

        if t2s and (t2_runs > 0 or t2_ov > 0):
            target = t1_runs + 1 if t1_runs > 0 else None
            return {
                "current_overs": t2_ov, "current_runs": t2_runs, "current_wickets": t2_wkts,
                "target": target, "batting_team": team2, "bowling_team": team1, "is_chase": True
            }
        elif t1s and (t1_runs > 0 or t1_ov > 0):
            return {
                "current_overs": t1_ov, "current_runs": t1_runs, "current_wickets": t1_wkts,
                "target": None, "batting_team": team1, "bowling_team": team2, "is_chase": False
            }

    status = str(obj.get("status") or "")
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*\((\d+(?:\.\d+)?)\s*ov\)", status)
    if m:
        runs = int(m.group(1))
        wkts = int(m.group(2))
        ov = float(m.group(3))
        st_low = norm(status)
        if norm(team2) in st_low and norm(team2).split()[0] in st_low:
            return {
                "current_overs": ov, "current_runs": runs, "current_wickets": wkts,
                "target": None, "batting_team": team2, "bowling_team": team1, "is_chase": True
            }
        return {
            "current_overs": ov, "current_runs": runs, "current_wickets": wkts,
            "target": None, "batting_team": team1, "bowling_team": team2, "is_chase": False
        }

    return None


def parse_next_flight(html):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, flags=re.S)
    combined = ""
    for c in chunks:
        try:
            combined += json.loads(f'"{c}"')
        except Exception:
            combined += c.replace('\\"', '"').replace("\\n", "\n")

    matches = []
    seen = set()
    for m in re.finditer(r'"matchInfo"\s*:\s*\{', combined):
        brace_idx = combined.find("{", m.start())
        if brace_idx == -1:
            continue
        raw = extract_balanced_json(combined, brace_idx)
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue

        mid = obj.get("matchId")
        if not mid or mid in seen:
            continue

        team1 = (obj.get("team1") or {}).get("teamName") or ""
        team2 = (obj.get("team2") or {}).get("teamName") or ""
        desc = obj.get("matchDesc") or ""
        fmt = obj.get("matchFormat") or ""
        series = obj.get("seriesName") or ""
        venue = (obj.get("venueInfo") or {}).get("ground") or ""
        city = (obj.get("venueInfo") or {}).get("city") or ""
        state = obj.get("stateTitle") or ""
        status = obj.get("status") or ""
        start_ts = obj.get("startDate") or 0

        title = f"{team1} vs {team2} - {desc}".strip(" -")
        category = classify_status(state, status)
        live_state = extract_live_state(obj, team1, team2) if category == "live" else None

        item = {
            "id": str(mid),
            "title": title,
            "team1": team1,
            "team2": team2,
            "format": fmt,
            "league": series,
            "venue": f"{venue}, {city}".strip(", "),
            "state": state,
            "status": status,
            "category": category,
            "startDate": str(start_ts),
            "live_state": live_state,
            **candidate_model_identity(team1, team2, fmt, series, title, start_ts, city)
        }
        if is_valid_match(item):
            seen.add(mid)
            matches.append(item)

    return matches


def _parse_espn_score(score_str, team_id, team_name, full_status):
    """ESPN competitor score string se live_state banata hai"""
    if not score_str:
        return None
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*\((\d+(?:\.\d+)?)\s*/\s*(\d+)?\s*ov", score_str)
    if not m:
        return None
    runs = int(m.group(1))
    wkts = int(m.group(2))
    ov = float(m.group(3))
    batting_team_id = full_status.get("battingTeamId")
    is_batting = (str(team_id) == str(batting_team_id)) if batting_team_id else True
    return {
        "current_overs": ov,
        "current_runs": runs,
        "current_wickets": wkts,
        "is_chase": False,
        "batting_team": team_name if is_batting else "",
        "bowling_team": ""
    }


def _walk_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _extract_playing_xi(payload):
    """Extract explicit Playing XI categories only; never promote a full squad/bench."""
    if not isinstance(payload, (dict, list)):
        return []
    found = []
    seen = set()
    xi_keys = {"playingxi", "playing11", "playingeleven", "playing_xi", "playing_11"}
    for obj in _walk_dicts(payload):
        for key, value in obj.items():
            normal_key = re.sub(r"[^a-z]", "", str(key).lower())
            if normal_key not in xi_keys:
                continue
            candidates = value if isinstance(value, list) else _dict_values(value)
            for player in candidates:
                if isinstance(player, str):
                    name = player.strip()
                    item = {"name": name} if name else None
                elif isinstance(player, dict):
                    if player.get("substitute") is True:
                        continue
                    name = (player.get("name") or player.get("fullName") or
                            player.get("playerName") or player.get("longName") or "").strip()
                    item = {
                        "name": name,
                        "player_id": player.get("id"),
                        "role": player.get("role") or player.get("specialist") or "",
                        "captain": bool(player.get("captain") or player.get("isCaptain")),
                        "keeper": bool(player.get("keeper") or player.get("isKeeper")),
                    } if name else None
                else:
                    item = None
                if item and item["name"].casefold() not in seen:
                    seen.add(item["name"].casefold())
                    found.append(item)
    return found


def _extract_playing_xi_from_squad_html(html):
    """Decode Cricbuzz's Next.js squad page and return XI only when both teams have 11."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html or "", flags=re.S)
    combined = ""
    for chunk in chunks:
        try:
            combined += json.loads(f'"{chunk}"')
        except (TypeError, ValueError):
            continue

    teams = []
    for team_key in ("team1", "team2"):
        match = re.search(r'"' + team_key + r'"\s*:\s*\{', combined)
        if not match:
            return []
        start = combined.find("{", match.start())
        raw = extract_balanced_json(combined, start)
        if not raw:
            return []
        try:
            team = json.loads(raw)
        except ValueError:
            return []
        team_info = team.get("team") or {}
        players = team.get("players") or {}
        xi_category = next(
            (value for key, value in players.items()
             if re.sub(r"[^a-z]", "", str(key).lower()) == "playingxi"),
            None
        )
        xi = _extract_playing_xi({"playing XI": xi_category}) if xi_category is not None else []
        if len(xi) != 11:
            return []
        for player in xi:
            player["team_id"] = team_info.get("teamId")
            player["team_name"] = team_info.get("teamName") or ""
        teams.extend(xi)

    return teams if len(teams) == 22 else []


def _extract_pitch_report(payload):
    """Return explicit pitch/conditions text only; do not infer a report from venue metadata."""
    if not isinstance(payload, (dict, list)):
        return ""
    preferred = {"pitchreport", "pitchdescription", "pitchcondition", "pitch"}
    for obj in _walk_dicts(payload):
        for key, value in obj.items():
            normal_key = re.sub(r"[^a-z]", "", str(key).lower())
            if normal_key in preferred and isinstance(value, str) and value.strip():
                return value.strip()
            if normal_key in preferred and isinstance(value, dict):
                for subkey in ("report", "description", "content", "text", "pitchReport"):
                    text = value.get(subkey)
                    if isinstance(text, str) and text.strip():
                        return text.strip()
    return ""


def _cricbuzz_extra_match_data(match_id):
    """Fetch confirmed XI from Cricbuzz's public squads page and optional pitch report."""
    base = "https://www.cricbuzz.com"
    squad_url = f"{base}/cricket-match-squads/{match_id}/x"
    squad_status = None
    xi = []
    try:
        response = requests.get(squad_url, headers=CRICBUZZ_HEADERS, timeout=8)
        squad_status = response.status_code
        if response.status_code == 200:
            xi = _extract_playing_xi_from_squad_html(response.text)
    except requests.RequestException:
        pass

    # Venue-info is retained as an optional source; absence is not inferred or fabricated.
    pitch_url = f"{base}/api/forecast/v1/venueInfo/{match_id}"
    pitch_payload, resolved_pitch_url, pitch_status = _first_json_url([pitch_url])
    pitch = _extract_pitch_report(pitch_payload)
    return {
        "playing_xi": xi,
        "playing_xi_available": bool(xi),
        "playing_xi_source": squad_url,
        "playing_xi_http_status": squad_status,
        "pitch_report": pitch,
        "pitch_report_available": bool(pitch),
        "pitch_report_source": resolved_pitch_url or pitch_url,
        "pitch_report_http_status": pitch_status,
    }


def enrich_cricbuzz_match(match):
    """Attach public Cricbuzz match-centre details without touching candidate artifacts."""
    match_id = str(match.get("id") or "")
    if not match_id.isdigit():
        return match

    live_payload = _cricbuzz_json(f"comm/{match_id}")
    if not isinstance(live_payload, dict):
        match["data_source"] = "cricbuzz"
        match["details_status"] = "unavailable"
        return match

    header = live_payload.get("matchHeader") or {}
    match.update(_cricbuzz_extra_match_data(match_id))
    toss = header.get("tossResults") or {}
    match["data_source"] = "cricbuzz"
    match["details_status"] = "available"
    match["toss_winner"] = toss.get("tossWinnerName") or toss.get("tossWinner") or ""
    decision = toss.get("decision") or toss.get("tossDecision") or ""
    decision_text = str(decision).strip().lower()
    match["toss_decision"] = "bat" if "bat" in decision_text else ("bowl" if any(x in decision_text for x in ("bowl", "field")) else "")
    match["match_result"] = header.get("result") or ""
    match["officials"] = {
        "umpire1": header.get("umpire1") or "",
        "umpire2": header.get("umpire2") or "",
        "third_umpire": header.get("thirdUmpire") or "",
        "referee": header.get("referee") or ""
    }
    match["players_of_match"] = header.get("playersOfTheMatch") or []
    match["match_type"] = header.get("matchType") or match.get("format") or ""
    series_name = header.get("seriesName") or match.get("league") or "UNMAPPED"
    match["league"] = series_name
    match["competition"] = series_name
    match["event_name"] = series_name
    identity = candidate_model_identity(
        match.get("team1"), match.get("team2"), match.get("format"),
        series_name, match.get("title"), match.get("startDate"),
        match.get("source_city") or ""
    )
    match.update(identity)

    mini = live_payload.get("miniscore") or {}
    bat = mini.get("batTeam") or {}
    bowl = mini.get("bowlTeam") or {}
    if bat:
        current_runs = bat.get("teamScore")
        current_wickets = bat.get("teamWkts")
        current_overs = bat.get("teamOvers")
        match["current_score"] = {
            "batting_team": bat.get("teamName") or "",
            "bowling_team": bowl.get("teamName") or "",
            "runs": current_runs,
            "wickets": current_wickets,
            "overs": current_overs,
            "run_rate": mini.get("currentRunRate"),
            "required_run_rate": mini.get("requiredRunRate"),
            "target": mini.get("target")
        }
        try:
            match["live_state"] = {
                "current_overs": float(current_overs or 0),
                "current_runs": int(current_runs or 0),
                "current_wickets": int(current_wickets or 0),
                "target": int(mini.get("target")) if mini.get("target") not in (None, "") else None,
                "batting_team": bat.get("teamName") or match.get("team1", ""),
                "bowling_team": bowl.get("teamName") or match.get("team2", ""),
                "is_chase": bool(mini.get("target"))
            }
        except (TypeError, ValueError):
            pass

    match["commentary"] = _extract_recent_commentary(live_payload)
    if match.get("category") in ("live", "finished"):
        score_payload = _cricbuzz_json(f"scorecard/{match_id}")
        if isinstance(score_payload, dict):
            match["scorecards"] = _normalise_scorecard(score_payload)
            score_header = score_payload.get("matchHeader") or {}
            match["match_result"] = score_header.get("result") or match.get("match_result") or ""
        else:
            match["scorecards"] = []

        if not match.get("commentary") and match.get("category") == "live":
            full_commentary = []
            for innings in match.get("scorecards") or []:
                innings_id = innings.get("innings_id")
                if innings_id is None:
                    continue
                commentary_payload = _cricbuzz_json(f"{match_id}/full-commentary/{innings_id}")
                full_commentary.extend(_extract_full_commentary(commentary_payload))
            match["commentary"] = full_commentary[:100]
    return match


def fetch_all_matches(force=False):
    now = time.time()
    if not force and (now - _cache["timestamp"] < CACHE_TTL) and _cache["matches"]:
        return _cache["matches"]

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9"
    }

    urls = [
        "https://www.cricbuzz.com/cricket-match/live-scores",
        "https://www.cricbuzz.com/cricket-schedule/upcoming-series/international",
        "https://www.cricbuzz.com/cricket-schedule/upcoming-series/league"
    ]

    all_matches = []
    seen_ids = set()
    debug = {}

    # 1. Cricbuzz primary
    for url in urls:
        try:
            r = requests.get(url, headers=headers, timeout=20)
            debug[url] = r.status_code
            if r.status_code == 200:
                found = parse_next_flight(r.text)
                for m in found:
                    if m["id"] not in seen_ids:
                        seen_ids.add(m["id"])
                        all_matches.append(m)
        except Exception as e:
            debug[url] = f"err: {str(e)[:80]}"

    all_matches = apply_24h_filter(all_matches)

    # Production match data is sourced only from Cricbuzz.
    cricbuzz_items = [(i, m) for i, m in enumerate(all_matches) if str(m.get("id") or "").isdigit()]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {i: pool.submit(enrich_cricbuzz_match, m) for i, m in cricbuzz_items}
        for i, future in futures.items():
            try:
                all_matches[i] = future.result()
            except Exception:
                all_matches[i]["data_source"] = "cricbuzz"
                all_matches[i]["details_status"] = "unavailable"

    _cache["timestamp"] = now
    _cache["matches"] = all_matches
    _cache["debug"] = debug
    return all_matches


def fetch_live_matches(force=False):
    return fetch_all_matches(force=force)


def get_debug():
    return _cache.get("debug", {})
