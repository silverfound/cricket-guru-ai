import time
import json
import re
import requests

CACHE_TTL = 600  # 10 minutes safe cache
_cache = {"timestamp": 0, "matches": [], "debug": {}}

MAJOR_LEAGUES = [
    "ipl", "indian premier league", "wpl", "women's premier league",
    "bbl", "big bash", "wbbl", "psl", "pakistan super league",
    "cpl", "caribbean premier league", "mlc", "major league cricket",
    "the hundred", "hundred", "ilt20", "international league t20",
    "sa20", "lpl", "lanka premier league", "bpl", "bangladesh premier league",
    "t20 blast", "vitality blast", "super smash"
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

    if any(k in s_status for k in ["won by", "match drawn", "no result", "abandoned", "tied"]):
        return "finished"
    if any(k in s_state for k in ["complete", "won", "draw", "abandon", "no result"]):
        return "finished"

    if "preview" in s_state or "upcoming" in s_state:
        return "upcoming"
    if "starts at" in s_status or "match starts" in s_status:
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
            "startDate": str(start_ts)
        }
        if is_valid_match(item):
            seen.add(mid)
            matches.append(item)

    return matches


def apply_24h_filter(matches):
    """
    24-hour strict filter:
    - Live: always keep
    - Upcoming: only if start time is within next 24 hours
    - Finished: only if started/finished within last 24 hours
    """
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

    _cache["timestamp"] = now
    _cache["matches"] = all_matches
    _cache["debug"] = debug
    return all_matches


def fetch_live_matches(force=False):
    return fetch_all_matches(force=force)


def get_debug():
    return _cache.get("debug", {})
