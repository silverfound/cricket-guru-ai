import time
import json
import re
import requests

# 10 minute ka cache (600 seconds)
CACHE_TTL = 600
_cache = {"timestamp": 0, "matches": []}

# Major Leagues aur International formats allow karne ke liye
MAJOR_LEAGUES = [
    "ipl", "wpl", "bbl", "wbbl", "psl", "cpl", "mlc", "the hundred", "hundred",
    "ilt20", "sa20", "lpl", "bpl", "super smash", "t20 blast", "vitality blast",
    "caribbean premier", "big bash", "premier league", "women's premier"
]

EXCLUDE_KEYWORDS = ["test", "first-class", "list a", "county", "ranji", "sheffield", "local", "club"]

def is_valid_match(match):
    title = (match.get("title") or "").lower()
    fmt = (match.get("format") or "").upper()
    league = (match.get("league") or "").lower()
    
    # Test matches bilkul nahi chahiye
    if "TEST" in fmt or any(k in title for k in ["test", "vs test"]):
        return False
    if any(ex in title for ex in ["first-class", "list a", "club", "local"]):
        return False

    # International T20I / ODI
    if fmt in ["T20I", "IT20", "ODI", "100BALL", "T20", "100"]:
        # Agar major league hai to allow
        if any(lg in league or lg in title for lg in MAJOR_LEAGUES):
            return True
        # Ya phir international match hai (team names mein country/known teams)
        return True
    
    return False


def parse_cricbuzz_flight(html):
    """Cricbuzz Next.js flight data se matches nikalta hai."""
    matches = []
    # Flight payload lines nikalna
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html)
    combined = ""
    for chunk in chunks:
        try:
            combined += json.loads(f'"{chunk}"')
        except Exception:
            combined += chunk

    # Simple match objects dhoondna
    # Cricbuzz flight data mein matchInfo ya match objects milte hain
    for m in re.finditer(r'"matchInfo":\{(.*?)\}', combined):
        try:
            obj = json.loads("{" + m.group(1) + "}")
            title = obj.get("matchDesc") or obj.get("matchTitle") or ""
            fmt = obj.get("matchFormat") or ""
            series = obj.get("seriesName") or ""
            match_id = obj.get("matchId")
            venue = obj.get("venueInfo", {}).get("ground") or ""
            team1 = obj.get("team1", {}).get("teamName") or ""
            team2 = obj.get("team2", {}).get("teamName") or ""
            state = obj.get("stateTitle") or ""
            status = obj.get("status") or ""
            
            item = {
                "id": match_id,
                "title": f"{team1} vs {team2} - {title}".strip(" -"),
                "team1": team1,
                "team2": team2,
                "format": fmt,
                "league": series,
                "venue": venue,
                "state": state,
                "status": status
            }
            if is_valid_match(item):
                matches.append(item)
        except Exception:
            continue

    return matches


def fetch_live_matches(force=False):
    """Cricbuzz se live/upcoming matches lata hai (10 min cache ke sath)."""
    now = time.time()
    if not force and (now - _cache["timestamp"] < CACHE_TTL) and _cache["matches"]:
        return _cache["matches"]

    url = "https://www.cricbuzz.com/cricket-match/live-scores"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9"
    }

    try:
        resp = requests.get(url, headers=headers, timeout=20)
        resp.raise_for_status()
        matches = parse_cricbuzz_flight(resp.text)
        # Agar flight se na mile to alternate simple fallback
        if not matches:
            matches = fallback_live_api(headers)
    except Exception as e:
        print("Scraper error:", e)
        matches = _cache["matches"]

    _cache["timestamp"] = now
    _cache["matches"] = matches
    return matches


def fallback_live_api(headers):
    """Alternate Cricbuzz live endpoint try karta hai."""
    try:
        r = requests.get("https://www.cricbuzz.com/api/mycricket/live", headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json()
            out = []
            for t in data.get("typeMatches", []):
                for sm in t.get("seriesMatches", []):
                    wraps = sm.get("seriesAdWrapper", {}).get("matches", [])
                    for w in wraps:
                        info = w.get("matchInfo", {})
                        item = {
                            "id": info.get("matchId"),
                            "title": info.get("matchDesc", ""),
                            "team1": info.get("team1", {}).get("teamName", ""),
                            "team2": info.get("team2", {}).get("teamName", ""),
                            "format": info.get("matchFormat", ""),
                            "league": info.get("seriesName", ""),
                            "venue": info.get("venueInfo", {}).get("ground", ""),
                            "state": info.get("stateTitle", ""),
                            "status": info.get("status", "")
                        }
                        if is_valid_match(item):
                            out.append(item)
            return out
    except Exception as e:
        print("Fallback error:", e)
    return []
