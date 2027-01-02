import time
import json
import re
import requests
from html.parser import HTMLParser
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

def cricbuzz_team_image_id(team):
    """Return Cricbuzz's numeric team image ID when the source provides one."""
    if not isinstance(team, dict):
        return ""
    image_id = team.get("imageId") or team.get("image_id") or team.get("imageid")
    value = str(image_id or "").strip()
    return value if value.isdigit() else ""


def cricbuzz_team_logo_url(image_id):
    """Build the public Cricbuzz CDN URL from its documented numeric image ID."""
    value = str(image_id or "").strip()
    if not value.isdigit():
        return ""
    return f"https://static.cricbuzz.com/a/img/v1/i1/c{value}/i.jpg"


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

        team1_obj = obj.get("team1") or {}
        team2_obj = obj.get("team2") or {}
        team1 = team1_obj.get("teamName") or team1_obj.get("name") or ""
        team2 = team2_obj.get("teamName") or team2_obj.get("name") or ""
        team1_image_id = cricbuzz_team_image_id(team1_obj)
        team2_image_id = cricbuzz_team_image_id(team2_obj)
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
            "team1_image_id": team1_image_id,
            "team2_image_id": team2_image_id,
            "team1_logo": cricbuzz_team_logo_url(team1_image_id),
            "team2_logo": cricbuzz_team_logo_url(team2_image_id),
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


CRICBUZZ_API_BASE = "https://www.cricbuzz.com/api/mcenter"
CRICBUZZ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.cricbuzz.com/"
}


def _cricbuzz_json(path):
    """Fetch one public Cricbuzz match-centre JSON resource; no API key is used."""
    try:
        response = requests.get(
            f"{CRICBUZZ_API_BASE}/{path.lstrip('/')}",
            headers=CRICBUZZ_HEADERS,
            timeout=8
        )
        if response.status_code != 200:
            return None
        return response.json()
    except (requests.RequestException, ValueError):
        return None


def _dict_values(value):
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, list):
        return value
    return []


def _normalise_scorecard(payload):
    """Keep useful scorecard fields in a stable app-friendly shape."""
    innings_out = []
    for innings in (payload or {}).get("scoreCard") or []:
        bat_details = innings.get("batTeamDetails") or {}
        bowl_details = innings.get("bowlTeamDetails") or {}
        score = innings.get("scoreDetails") or {}
        innings_out.append({
            "innings_id": innings.get("inningsId"),
            "innings_name": innings.get("inningsName") or bat_details.get("batTeamName", ""),
            "batting_team": bat_details.get("batTeamName") or "",
            "bowling_team": bowl_details.get("bowlTeamName") or "",
            "runs": score.get("runs"),
            "wickets": score.get("wickets"),
            "overs": score.get("overs"),
            "run_rate": score.get("runRate"),
            "extras": innings.get("extrasData") or {},
            "batters": _dict_values(bat_details.get("batsmenData")),
            "bowlers": _dict_values(bowl_details.get("bowlersData")),
            "fall_of_wickets": _dict_values(innings.get("wicketsData")),
            "partnerships": _dict_values(innings.get("partnershipsData"))
        })
    return innings_out



class _CommentaryHTMLNode:
    def __init__(self, tag="root"):
        self.tag = tag
        self.children = []

    def text(self):
        return "".join(child.text() if isinstance(child, _CommentaryHTMLNode) else child
                       for child in self.children)


class _CommentaryHTMLTreeParser(HTMLParser):
    """Small standard-library HTML tree used to keep Full Commentary sections together."""
    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _CommentaryHTMLNode()
        self.stack = [self.root]

    BLOCK_TAGS = {"article", "br", "div", "h1", "h2", "h3", "h4", "li",
                  "p", "section", "tr"}

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.stack[-1].children.append("\n")
        node = _CommentaryHTMLNode(tag)
        self.stack[-1].children.append(node)
        if tag not in self.VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.stack[-1].children.append("\n")
        self.stack[-1].children.append(_CommentaryHTMLNode(tag))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break
        if tag in self.BLOCK_TAGS:
            self.stack[-1].children.append("\n")

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def _commentary_html_text(html):
    parser = _CommentaryHTMLTreeParser()
    try:
        parser.feed(str(html or ""))
        parser.close()
    except Exception:
        return "", None
    return parser.root.text(), parser.root


def _extract_full_commentary_page_details(html, team1, team2):
    """Read confirmed teams, toss and pitch only from Cricbuzz Full Commentary HTML."""
    full_text, root = _commentary_html_text(html)
    if not full_text:
        return {"playing_xi": [], "pitch_report": "", "toss_winner": "", "toss_decision": ""}

    normalise = lambda value: re.sub(r"[^a-z0-9]", "", str(value or "").casefold())
    wanted_teams = {normalise(team1): str(team1 or ""), normalise(team2): str(team2 or "")}
    playing_xi = []
    found_teams = set()
    for raw_line in full_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        match = re.match(r"^(.+?)\s*\(Playing\s+XI\)\s*:\s*(.+)$", line, re.IGNORECASE)
        if not match:
            continue
        team_label, player_text = match.groups()
        team_key = normalise(team_label)
        if team_key not in wanted_teams:
            continue
        team_name = wanted_teams[team_key]
        player_text = re.sub(r"\s*\((?:No\s*[-–—].*|Note\s*:.*)\)\s*$", "", player_text, flags=re.IGNORECASE)
        names = [re.sub(r"\s+", " ", name).strip() for name in player_text.split(",")]
        names = [name for name in names if name]
        if len(names) < 11:
            continue
        found_teams.add(team_key)
        for name in names:
            playing_xi.append({
                "name": name,
                "team_name": team_name,
                "captain": bool(re.search(r"\(\s*c\s*\)", name, re.IGNORECASE)),
                "keeper": bool(re.search(r"\(\s*(?:wk|w|k)\s*\)", name, re.IGNORECASE)),
                "designated": bool(re.search(r"designated", name, re.IGNORECASE)),
                "source": "Cricbuzz Full Commentary"
            })

    pitch_report = ""
    if root is not None:
        nodes = []
        def visit(node):
            if isinstance(node, _CommentaryHTMLNode):
                nodes.append(node)
                for child in node.children:
                    visit(child)
        visit(root)
        candidates = []
        prefix = re.compile(
            r"^Pitch\s+Report(?:\s*\([^)]*\))?\s*(?:\|\s*[^:]{1,120})?\s*(?::|[-–—])?\s*(.+)$",
            re.IGNORECASE
        )
        for node in nodes:
            if node.tag not in ("div", "section", "article", "p", "li"):
                continue
            block_text = re.sub(r"\s+", " ", node.text()).strip()
            marker = prefix.search(block_text)
            if not marker:
                continue
            body = marker.group(1).strip()
            if 20 <= len(body) <= 1800:
                candidates.append((len(body), body))
        if candidates:
            long_candidates = [item for item in candidates if item[0] >= 600]
            pitch_report = (
                min(long_candidates, key=lambda item: item[0])[1]
                if long_candidates else max(candidates, key=lambda item: item[0])[1]
            )

    toss_winner = ""
    toss_decision = ""
    toss_patterns = (
        re.compile(r"(.+?)\s+have\s+won\s+the\s+toss\s+and\s+have\s+opted\s+to\s+(bat|bowl|field)\b", re.IGNORECASE),
        re.compile(r"Toss\s*:\s*(.+?)\s*\((Batting|Bowling|Fielding)\)", re.IGNORECASE),
    )
    for pattern in toss_patterns:
        match = pattern.search(full_text)
        if not match:
            continue
        team = match.group(1).strip()
        if normalise(team) in wanted_teams:
            toss_winner = wanted_teams[normalise(team)]
            decision = match.group(2).casefold()
            toss_decision = "bat" if decision in ("bat", "batting") else "bowl"
            break

    return {
        "playing_xi": playing_xi,
        "playing_xi_available": len(found_teams) == 2,
        "playing_xi_source": "Cricbuzz Full Commentary" if playing_xi else "",
        "pitch_report": pitch_report,
        "pitch_report_available": bool(pitch_report),
        "pitch_report_source": "Cricbuzz Full Commentary" if pitch_report else "",
        "toss_winner": toss_winner,
        "toss_decision": toss_decision,
    }


def _full_commentary_url_from_match_page(html, match_id):
    """Resolve Cricbuzz's dedicated Full Commentary tab URL from the match centre."""
    pattern = re.compile(
        r"""href=["']([^"']*live-cricket-full-commentary/"""
        + re.escape(str(match_id))
        + r"""[^"']*)["']""",
        re.IGNORECASE,
    )
    match = pattern.search(str(html or ""))
    if not match:
        return ""
    from urllib.parse import urljoin
    return urljoin("https://www.cricbuzz.com", match.group(1))


def _fetch_full_commentary_page_details(match_id, team1, team2):
    """Resolve and fetch Cricbuzz's dedicated Full Commentary page, not the info tab."""
    match_url = f"https://www.cricbuzz.com/live-cricket-scores/{match_id}"
    try:
        match_response = requests.get(match_url, headers=CRICBUZZ_HEADERS, timeout=12)
        if match_response.status_code != 200:
            return {}, match_response.status_code
        commentary_url = _full_commentary_url_from_match_page(
            match_response.text, match_id
        )
        if not commentary_url:
            return {}, match_response.status_code
        commentary_response = requests.get(
            commentary_url, headers=CRICBUZZ_HEADERS, timeout=12
        )
        if commentary_response.status_code != 200:
            return {}, commentary_response.status_code
        details = _extract_full_commentary_page_details(
            commentary_response.text, team1, team2
        )
        details["playing_xi_source"] = commentary_url if details.get("playing_xi") else ""
        details["pitch_report_source"] = commentary_url if details.get("pitch_report") else ""
        return details, commentary_response.status_code
    except requests.RequestException:
        return {}, None


def _extract_recent_commentary(payload):
    section = (payload or {}).get("matchCommentary") or {}
    if isinstance(section, list):
        entries = section
    else:
        entries = section.get("commentaryList") or section.get("commentary") or []
    if isinstance(entries, dict):
        entries = list(entries.values())
    result = []
    for item in entries if isinstance(entries, list) else []:
        if not isinstance(item, dict):
            continue
        result.append({
            "text": item.get("commText") or item.get("commentary") or item.get("text") or "",
            "over": item.get("overNumber") or item.get("over") or "",
            "timestamp": item.get("timestamp") or item.get("eventTime") or None,
            "event": item.get("event") or "",
            "label": item.get("label") or item.get("title") or item.get("header") or item.get("type") or ""
        })
    return [x for x in result if x["text"]]


def _extract_full_commentary(payload, innings_id=None):
    """Normalise Cricbuzz full-commentary response for all returned innings."""
    groups = (payload or {}).get("commentary") or []
    if isinstance(groups, dict):
        groups = list(groups.values())
    result = []
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict):
            continue
        entries = group.get("commentaryList") or []
        if isinstance(entries, dict):
            entries = list(entries.values())
        for item in entries if isinstance(entries, list) else []:
            if not isinstance(item, dict):
                continue
            text = item.get("commText") or item.get("commentary") or item.get("text") or ""
            separator = (
                item.get("overSeparator") or item.get("overSep") or
                item.get("over_separator") or item.get("overBreak") or {}
            )
            if text or separator:
                result.append({
                    "text": text,
                    "over": item.get("overNumber") or item.get("over") or "",
                    "ball": item.get("ballNbr") or item.get("ballNumber") or "",
                    "timestamp": item.get("timestamp") or None,
                    "event": item.get("event") or "",
                    "label": item.get("label") or item.get("title") or item.get("header") or item.get("type") or "",
                    "batting_team": item.get("batTeamName") or "",
                    "innings_id": innings_id or group.get("inningsId") or group.get("inningsID"),
                    "over_separator": separator if isinstance(separator, dict) else {}
                })
    return result

def _checkpoint_actuals_from_commentary(entries, match, innings_number):
    """Use Cricbuzz over-break scorecards for exact checkpoint actuals only."""
    fmt = str(match.get("model_format") or match.get("format") or "").upper()
    if fmt in ("100BALL", "THE_HUNDRED", "HUNDRED"):
        per_over, checkpoints = 5, {25, 50, 75, 100}
    elif fmt == "ODI":
        per_over, checkpoints = 6, {60, 120, 180, 240, 300}
    else:
        per_over, checkpoints = 6, {36, 60, 90, 120}

    actuals = {}
    for entry in entries if isinstance(entries, list) else []:
        separator = entry.get("over_separator") if isinstance(entry, dict) else None
        if not isinstance(separator, dict) or not separator:
            continue
        over_raw = separator.get("overNum") or separator.get("overNumber") or separator.get("over") or entry.get("over")
        try:
            completed_overs = int(float(str(over_raw).strip()))
        except (TypeError, ValueError):
            continue
        balls = completed_overs * per_over
        if balls not in checkpoints:
            continue
        raw_score = separator.get("score")
        runs = separator.get("runs")
        wickets = separator.get("wickets")
        if isinstance(raw_score, dict):
            runs = raw_score.get("runs", runs)
            wickets = raw_score.get("wickets", wickets)
        elif isinstance(raw_score, (int, float)):
            runs = raw_score if runs is None else runs
        elif isinstance(raw_score, str):
            score_match = re.search(r"(\d+)\s*/\s*(\d+)", raw_score)
            if score_match:
                runs = runs if runs is not None else score_match.group(1)
                wickets = wickets if wickets is not None else score_match.group(2)
        try:
            runs, wickets = int(runs), int(wickets)
        except (TypeError, ValueError):
            continue
        team = separator.get("battingTeamName") or separator.get("batTeamName") or separator.get("batting_team") or entry.get("batting_team") or ""
        actuals[balls] = {
            "innings": int(innings_number), "balls": balls, "score": runs,
            "wickets": wickets, "batting_team": str(team or ""),
            "source": "cricbuzz_over_summary"
        }
    return [actuals[key] for key in sorted(actuals)]




def _first_json_url(urls):
    """Try known Cricbuzz match-centre resources and return the first JSON payload."""
    for url in urls:
        try:
            response = requests.get(url, headers=CRICBUZZ_HEADERS, timeout=8)
            if response.status_code == 200:
                payload = response.json()
                if isinstance(payload, (dict, list)) and payload:
                    return payload, url, response.status_code
        except (requests.RequestException, ValueError):
            continue
    return None, "", None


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
    team_xi_counts = []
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
        if not 11 <= len(xi) <= 12:
            return []
        team_xi_counts.append(len(xi))
        for player in xi:
            player["team_id"] = team_info.get("teamId")
            player["team_name"] = team_info.get("teamName") or ""
        teams.extend(xi)

    return teams if len(team_xi_counts) == 2 and all(11 <= count <= 12 for count in team_xi_counts) else []


def _extract_labeled_timeline_report(entries, label):
    """Extract only entries explicitly headed/labeled as a timeline report."""
    if not isinstance(entries, list):
        return ""
    wanted = re.sub(r"[^a-z]", "", str(label or "").casefold())
    parts = []
    seen = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        explicit_label = str(item.get("label") or item.get("event") or "").strip()
        heading = re.sub(r"[^a-z]", "", explicit_label.casefold())
        clean_text = re.sub(r"<[^>]+>", " ", text)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()
        # Cricbuzz can publish the heading as a separate event/label or prefix it
        # to the commentary text (including numbered multi-part reports).
        match = re.match(
            r"^" + re.escape(str(label)) + r"(?:\s*\(\s*\d+\s*/\s*\d+\s*\))?\s*(?:[:|–—-]\s*)?(.*)$",
            clean_text, flags=re.IGNORECASE
        )
        body = ""
        if heading == wanted:
            body = clean_text if clean_text.casefold() != explicit_label.casefold() else ""
        elif match:
            body = match.group(1).strip()
            # Full Commentary sometimes prefixes the report with presenter names.
            body = re.sub(r"^[^:|]{1,100}:\s*", "", body)
        if body and body.casefold() not in seen:
            seen.add(body.casefold())
            parts.append(body)
    return "\n".join(parts).strip()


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
    """Fetch confirmed XI only from the match's dedicated Cricbuzz Squads tab."""
    base = "https://www.cricbuzz.com"
    match_url = f"{base}/live-cricket-scores/{match_id}"
    squad_url = ""
    squad_status = None
    xi = []
    try:
        page = requests.get(match_url, headers=CRICBUZZ_HEADERS, timeout=8)
        if page.status_code == 200:
            pattern = re.compile(
                r"""href=["']([^"']*/cricket-match-squads/"""
                + re.escape(str(match_id))
                + r"""[^"']*)["']""",
                re.IGNORECASE,
            )
            found = pattern.search(page.text)
            if found:
                from urllib.parse import urljoin
                squad_url = urljoin(base, found.group(1))
        if not squad_url:
            # Keep a deterministic fallback for older Cricbuzz match-centre markup.
            squad_url = f"{base}/cricket-match-squads/{match_id}/x"
        response = requests.get(squad_url, headers=CRICBUZZ_HEADERS, timeout=8)
        squad_status = response.status_code
        if response.status_code == 200:
            xi = _extract_playing_xi_from_squad_html(response.text)
    except requests.RequestException:
        pass

    return {
        "playing_xi": xi,
        "playing_xi_available": len(xi) >= 22,
        "playing_xi_source": squad_url if len(xi) == 22 else "",
        "playing_xi_http_status": squad_status,
        # No venue guide or squad metadata is substituted for a match-specific report.
        "pitch_report": "",
        "pitch_report_available": False,
        "pitch_report_source": "",
        "pitch_report_http_status": None,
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
    match["playing_xi"] = []
    match["playing_xi_available"] = False
    match["playing_xi_source"] = ""
    # The match-centre header can also carry team image IDs; use it as a
    # fallback for older listing payloads, without guessing by team name.
    for side in ("team1", "team2"):
        team_meta = header.get(side) or {}
        image_id = cricbuzz_team_image_id(team_meta) or str(match.get(f"{side}_image_id") or "")
        if image_id:
            match[f"{side}_image_id"] = image_id
            match[f"{side}_logo"] = cricbuzz_team_logo_url(image_id)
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

    # Some Cricbuzz match-centre responses omit miniscore overs while retaining
    # the authoritative innings scores under matchScore.team1Score/team2Score.
    score_live = extract_live_state(live_payload, match.get("team1"), match.get("team2"))
    current_live = match.get("live_state") or {}
    if score_live and (
        not current_live
        or current_live.get("current_overs") in (None, "", 0, 0.0)
        or current_live.get("current_runs") in (None, "")
    ):
        match["live_state"] = score_live
        match["current_score"] = {
            "batting_team": score_live.get("batting_team") or "",
            "bowling_team": score_live.get("bowling_team") or "",
            "runs": score_live.get("current_runs"),
            "wickets": score_live.get("current_wickets"),
            "overs": score_live.get("current_overs"),
            "target": score_live.get("target"),
        }

    match["commentary"] = _extract_recent_commentary(live_payload)
    timeline_entries = list(match["commentary"])
    pitch_report = _extract_pitch_report(live_payload)
    pitch_report_source = "Cricbuzz match data" if pitch_report else ""
    if not pitch_report:
        pitch_report = _extract_labeled_timeline_report(timeline_entries, "Pitch report")
        if pitch_report:
            pitch_report_source = "Cricbuzz live commentary timeline"

    if match.get("category") in ("live", "finished"):
        score_payload = _cricbuzz_json(f"scorecard/{match_id}")
        if isinstance(score_payload, dict):
            match["scorecards"] = _normalise_scorecard(score_payload)
            if not pitch_report:
                pitch_report = _extract_pitch_report(score_payload)
                if pitch_report:
                    pitch_report_source = "Cricbuzz scorecard data"
            score_header = score_payload.get("matchHeader") or {}
            match["match_result"] = score_header.get("result") or match.get("match_result") or ""
        else:
            match["scorecards"] = []

        # Read the same live timeline's innings commentary even when recent
        # commentary already exists: toss/pitch/XI announcements can be older.
        full_commentary = []
        for innings in match.get("scorecards") or []:
            innings_id = innings.get("innings_id")
            if innings_id is None:
                continue
            commentary_payload = _cricbuzz_json(f"{match_id}/full-commentary/{innings_id}")
            if not pitch_report:
                pitch_report = _extract_pitch_report(commentary_payload)
                if pitch_report:
                    pitch_report_source = "Cricbuzz full commentary data"
            innings_commentary = _extract_full_commentary(commentary_payload, innings_id=innings_id)
            full_commentary.extend(innings_commentary)
            innings_number = next(
                (index for index, row in enumerate(match.get("scorecards") or [], start=1)
                 if str(row.get("innings_id")) == str(innings_id)),
                1
            )
            match.setdefault("checkpoint_actuals", []).extend(
                _checkpoint_actuals_from_commentary(innings_commentary, match, innings_number)
            )
        if full_commentary:
            timeline_entries.extend(full_commentary)
            if not pitch_report:
                pitch_report = _extract_labeled_timeline_report(full_commentary, "Pitch report")
                if pitch_report:
                    pitch_report_source = "Cricbuzz full commentary timeline"
        if not match.get("commentary"):
            match["commentary"] = full_commentary[:100]

    # Confirmed XI belongs to the dedicated Squads tab. Accept it only when
    # Cricbuzz exposes 11 players under Playing XI for both teams; bench/squad
    # lists are never promoted to confirmed starters.
    extra = _cricbuzz_extra_match_data(match_id)
    match["playing_xi"] = extra.get("playing_xi") or []
    match["playing_xi_available"] = bool(extra.get("playing_xi_available"))
    match["playing_xi_source"] = extra.get("playing_xi_source") or ""
    match["playing_xi_http_status"] = extra.get("playing_xi_http_status")

    if match.get("category") in ("live", "finished") or match.get("toss_winner"):
        pitch_report_details, pitch_report_status = _fetch_full_commentary_page_details(
            match_id, match.get("team1"), match.get("team2")
        )
    else:
        pitch_report_details, pitch_report_status = {}, None
    if not pitch_report:
        pitch_report = pitch_report_details.get("pitch_report") or ""
        if pitch_report:
            pitch_report_source = "Cricbuzz Full Commentary page"
    if not match.get("toss_winner") and pitch_report_details.get("toss_winner"):
        match["toss_winner"] = pitch_report_details["toss_winner"]
    if not match.get("toss_decision") and pitch_report_details.get("toss_decision"):
        match["toss_decision"] = pitch_report_details["toss_decision"]
    match["pitch_report"] = pitch_report
    match["pitch_report_available"] = bool(pitch_report)
    match["pitch_report_source"] = pitch_report_source
    match["pitch_report_http_status"] = pitch_report_status
    match["match_centre_source"] = "Cricbuzz Match Centre + Squads"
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

    # Cricbuzz is the sole production match-data source.
    all_matches = apply_24h_filter(all_matches)

    # Enrich only numeric Cricbuzz match IDs.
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
