import time
import json
import re
import requests

CACHE_TTL = 600  # 10 minute
_cache = {"timestamp": 0, "matches": [], "debug": {}}

MAJOR_LEAGUES = [
    "ipl", "indian premier league", "wpl", "women's premier league",
    "bbl", "big bash", "wbbl", "psl", "pakistan super league",
    "cpl", "caribbean premier league", "mlc", "major league cricket",
    "the hundred", "hundred", "ilt20", "international league t20",
    "sa20", "lpl", "lanka premier league", "bpl", "bangladesh premier league",
    "t20 blast", "vitality blast", "super smash", "lca", "legends league"
]

INTL_KEYWORDS = [
    "india", "australia", "england", "pakistan", "south africa", "new zealand",
    "sri lanka", "bangladesh", "afghanistan", "west indies", "ireland", "zimbabwe",
    "scotland", "netherlands", "namibia", "usa", "united states", "oman", "nepal",
    "uae", "united arab emirates", "canada", "hong kong", "papua new guinea",
    "italy", "germany", "jersey", "kenya", "uganda", "malaysia", "singapore"
]

def norm(s):
    return str(s or "").strip().lower()

def is_valid_match(match):
    title = norm(match.get("title"))
    fmt = (match.get("format") or "").upper()
    league = norm(match.get("league"))
    teams_text = norm(f"{match.get('team1','')} {match.get('team2','')} {title}")

    # Test / First-class / Local club bilkul nahi chahiye
    if "TEST" in fmt or "test" in title:
        return False
    if any(x in title for x in ["first-class", "list a", "club", "local", "county championship"]):
        return False

    # Sirf T20/T20I/ODI/100-ball formats
    if not any(f in fmt for f in ["T20", "ODI", "100", "IT20"]) and fmt != "":
        return False

    # Major League check
    if any(lg in league or lg in title for lg in MAJOR_LEAGUES):
        return True

    # International teams check (Men ya Women)
    if any(country in teams_text for country in INTL_KEYWORDS):
        # ODI ya T20I international
        if any(k in title or k in league for k in ["odi", "t20i", "it20", "women", "international"]):
            return True
        if fmt in ["T20I", "IT20", "ODI"]:
            return True

    return False

def extract_balanced_json(text, start_idx):
    """start_idx '{' par ho, balanced object nikaal kar return kare."""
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
    """Cricbuzz Next.js flight data se saare matches nikaalta hai."""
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
            "startDate": start_ts
        }
        if is_valid_match(item):
            seen.add(mid)
            matches.append(item)

    return matches

def fetch_live_matches(force=False):
    """Live + Upcoming 24h matches Cricbuzz se lata hai."""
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

    # Agar flight se kuch na mile to alternate JSON API try karo
    if not all_matches:
        for api_url in [
            "https://www.cricbuzz.com/api/mycricket/live",
            "https://www.cricbuzz.com/api/mycricket/upcoming"
        ]:
            try:
                r = requests.get(api_url, headers=headers, timeout=15)
                debug[api_url] = r.status_code
                if r.status_code == 200:
                    data = r.json()
                    for t in data.get("typeMatches", []):
                        for sm in t.get("seriesMatches", []):
                            for w in (sm.get("seriesAdWrapper", {}).get("matches", [])):
                                info = w.get("matchInfo", {})
                                item = {
                                    "id": str(info.get("matchId")),
                                    "title": info.get("matchDesc", ""),
                                    "team1": (info.get("team1") or {}).get("teamName", ""),
                                    "team2": (info.get("team2") or {}).get("teamName", ""),
                                    "format": info.get("matchFormat", ""),
                                    "league": info.get("seriesName", ""),
                                    "venue": (info.get("venueInfo") or {}).get("ground", ""),
                                    "state": info.get("stateTitle", ""),
                                    "status": info.get("status", ""),
                                    "startDate": info.get("startDate", 0)
                                }
                                if item["id"] not in seen_ids and is_valid_match(item):
                                    seen_ids.add(item["id"])
                                    all_matches.append(item)
            except Exception as e:
                debug[api_url] = f"err: {str(e)[:80]}"

    _cache["timestamp"] = now
    _cache["matches"] = all_matches
    _cache["debug"] = debug
    return all_matches

def get_debug():
    return _cache.get("debug", {})
