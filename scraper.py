import time
import json
import re
import requests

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


def fetch_espn_matches():
    """ESPN public header endpoint se matches lata hai (men's + women's)"""
    url = "https://site.web.api.espn.com/apis/personalized/v2/scoreboard/header?sport=cricket"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json"
    }
    out = []
    debug = {}
    try:
        r = requests.get(url, headers=headers, timeout=20)
        debug["espn"] = r.status_code
        if r.status_code != 200:
            return out, debug

        data = r.json()
        sports = data.get("sports") or []
        if not sports:
            return out, debug

        leagues = sports[0].get("leagues") or []
        for league in leagues:
            league_name = league.get("name") or ""
            events = league.get("events") or []
            for ev in events:
                ev_id = ev.get("id")
                if not ev_id:
                    continue

                name = ev.get("name") or ""
                short_name = ev.get("shortName") or ""
                date_iso = ev.get("date") or ""
                status_code = norm(ev.get("status"))
                summary = ev.get("summary") or ""
                desc = ev.get("description") or ""
                location = ev.get("location") or ""

                # Format detect
                fmt = ""
                if "test" in norm(desc) or "test" in norm(name):
                    fmt = "TEST"
                elif "odi" in norm(desc) or "one-day" in norm(desc):
                    fmt = "ODI"
                elif "t20" in norm(desc) or "twenty20" in norm(desc):
                    fmt = "T20"
                elif "100" in norm(desc):
                    fmt = "100BALL"

                # Test matches skip
                if fmt == "TEST":
                    continue

                competitors = ev.get("competitors") or []
                if len(competitors) < 2:
                    continue

                t1_obj = competitors[0]
                t2_obj = competitors[1]
                team1 = t1_obj.get("displayName") or t1_obj.get("name") or ""
                team2 = t2_obj.get("displayName") or t2_obj.get("name") or ""

                winner_obj = None
                for c in competitors:
                    if c.get("winner") is True:
                        winner_obj = c
                        break

                # Category
                if status_code in ["post", "final"] or "won" in norm(summary):
                    category = "finished"
                elif status_code in ["pre", "scheduled"] or "scheduled" in norm(summary):
                    category = "upcoming"
                else:
                    category = "live"

                full_status = ev.get("fullStatus") or {}
                toss_text = full_status.get("longSummary") or ""
                state_text = toss_text or summary or ""

                # Timestamp ms for 24h filter
                ts_ms = 0
                if date_iso:
                    try:
                        from datetime import datetime, timezone
                        dt = datetime.fromisoformat(date_iso.replace("Z", "+00:00"))
                        ts_ms = int(dt.timestamp() * 1000)
                    except Exception:
                        ts_ms = 0

                live_state = None
                if category == "live":
                    s1 = t1_obj.get("score") or ""
                    s2 = t2_obj.get("score") or ""
                    if s1:
                        live_state = _parse_espn_score(s1, t1_obj.get("id"), team1, full_status)
                    if live_state and live_state.get("batting_team") == "" and s2:
                        live_state = _parse_espn_score(s2, t2_obj.get("id"), team2, full_status)

                item = {
                    "id": f"espn_{ev_id}",
                    "title": name,
                    "team1": team1,
                    "team2": team2,
                    "format": fmt or "T20",
                    "league": league_name,
                    "venue": location,
                    "state": state_text,
                    "status": summary or status_code,
                    "category": category,
                    "startDate": str(ts_ms) if ts_ms else "",
                    "live_state": live_state,
                    **candidate_model_identity(team1, team2, fmt, league_name, name, date_iso, location)
                }
                if is_valid_match(item):
                    out.append(item)
    except Exception as e:
        debug["espn_err"] = str(e)[:100]

    return out, debug


def apply_24h_filter(matches):
    now_ms = time.time() * 1000.0
    window_ms = 24 * 3600 * 1000.0
    out = []

    for m in matches:
        cat = m.get("category")
        ts_raw = m.get("startDate")
        try:
            ts = float(ts_raw) if ts_raw not in (None, "", "0", 0) else 0.0
        except Exception:
            ts = 0.0

        if cat == "live":
            out.append(m)
            continue

        if cat == "upcoming":
            if ts <= 0 or (now_ms - 3600 * 1000 <= ts <= now_ms + window_ms):
                out.append(m)
            continue

        if cat == "finished":
            if ts <= 0 or (ts >= now_ms - window_ms):
                out.append(m)
            continue

    return out


def _dedup_key(m):
    t1 = norm(m.get("team1"))
    t2 = norm(m.get("team2"))
    pair = tuple(sorted([t1, t2]))
    date_part = ""
    ts_raw = m.get("startDate")
    if ts_raw:
        try:
            ts = float(ts_raw)
            if ts > 1e11:
                date_part = time.strftime("%Y-%m-%d", time.gmtime(ts / 1000.0))
            else:
                date_part = str(int(ts))[:8]
        except Exception:
            date_part = ""
    return (pair[0], pair[1], date_part)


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

    # 2. ESPN fallback
    espn_matches, espn_debug = fetch_espn_matches()
    debug.update(espn_debug)

    existing_keys = {_dedup_key(m) for m in all_matches}
    for m in espn_matches:
        k = _dedup_key(m)
        if m["id"] not in seen_ids and k not in existing_keys:
            seen_ids.add(m["id"])
            existing_keys.add(k)
            all_matches.append(m)

    all_matches = apply_24h_filter(all_matches)

    _cache["timestamp"] = now
    _cache["matches"] = all_matches
    _cache["debug"] = debug
    return all_matches


def fetch_live_matches(force=False):
    return fetch_all_matches(force=force)


def get_debug():
    return _cache.get("debug", {})
