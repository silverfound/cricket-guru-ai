import os
import json
import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from scraper import fetch_all_matches, get_debug
from ui import UI_HTML
from candidate_runtime import predict_match as predict_candidate_match, predict_checkpoint as predict_candidate_checkpoint


class CandidateMatchRequest(BaseModel):
    team1: str
    team2: str
    category: str
    gender: str
    format_type: str
    venue: str
    match_date: str
    competition: str = "UNMAPPED"
    event_name: str = "UNMAPPED"
    source_city: str | None = None
    first_innings_batting_team: str | None = None
    toss_winner: str | None = None
    toss_decision: str | None = None


class CandidateCheckpointRequest(CandidateMatchRequest):
    innings: int
    batting_team: str
    bowling_team: str
    checkpoint_balls: int
    score: int
    wickets: int
    target: int | None = None


app = FastAPI(title="Cricket Guru AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

LOG_DIR = "data"
LOG_PATH = os.path.join(LOG_DIR, "predictions_log.json")

GIST_ID = os.environ.get("GIST_ID", "").strip()
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GIST_FILE = os.environ.get("GIST_FILENAME", "predictions_log.json").strip()

_gist_loaded = False


def norm(s):
    return str(s or "").strip().lower()


def _load_from_gist():
    if not GIST_ID or not GITHUB_TOKEN:
        return None
    try:
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json"
        }
        r = requests.get(f"https://api.github.com/gists/{GIST_ID}", headers=headers, timeout=15)
        if r.status_code == 200:
            files = r.json().get("files") or {}
            fobj = files.get(GIST_FILE)
            if fobj and fobj.get("content"):
                return json.loads(fobj["content"])
    except Exception as e:
        print("Gist load warning:", e)
    return None


def _save_to_gist(log):
    if not GIST_ID or not GITHUB_TOKEN:
        return
    try:
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json"
        }
        payload = {
            "files": {
                GIST_FILE: {
                    "content": json.dumps(log, indent=2)
                }
            }
        }
        requests.patch(f"https://api.github.com/gists/{GIST_ID}", headers=headers, json=payload, timeout=15)
    except Exception as e:
        print("Gist save warning:", e)


def load_log():
    global _gist_loaded
    local_log = {}
    try:
        if os.path.exists(LOG_PATH):
            with open(LOG_PATH, "r", encoding="utf-8") as f:
                local_log = json.load(f)
    except Exception:
        local_log = {}

    if not _gist_loaded:
        _gist_loaded = True
        remote = _load_from_gist()
        if remote and isinstance(remote, dict):
            local_log.update(remote)
            save_log(local_log, push_gist=False)

    return local_log


def save_log(log, push_gist=True):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            json.dump(log, f, indent=2)
    except Exception as e:
        print("Local log save warning:", e)

    if push_gist:
        _save_to_gist(log)


def detect_actual_winner(m):
    status = norm(m.get("status"))
    state = norm(m.get("state"))
    t1 = norm(m.get("team1"))
    t2 = norm(m.get("team2"))

    if any(x in status for x in ["drawn", "no result", "abandoned", "tied"]):
        return None
    if "won" not in status and "won" not in state:
        return None

    if t1 and (t1 in status or t1 in state):
        return m.get("team1")
    if t2 and (t2 in status or t2 in state):
        return m.get("team2")

    first_t1 = t1.split()[0] if t1 else ""
    first_t2 = t2.split()[0] if t2 else ""
    if first_t1 and (first_t1 in state or first_t1 in status):
        return m.get("team1")
    if first_t2 and (first_t2 in state or first_t2 in status):
        return m.get("team2")
    return None


def _candidate_payload(match, first_batting=None, toss_winner=None, toss_decision=None):
    if not match.get("model_category") or not match.get("model_gender") or not match.get("model_format"):
        return None
    if not match.get("model_match_date") or not match.get("venue"):
        return None
    payload = {
        "team1": match.get("team1"), "team2": match.get("team2"),
        "category": match.get("model_category"), "gender": match.get("model_gender"),
        "format_type": match.get("model_format"), "venue": match.get("venue"),
        "match_date": match.get("model_match_date"),
        "competition": match.get("competition") or match.get("league") or "UNMAPPED",
        "event_name": match.get("event_name") or match.get("title") or "UNMAPPED",
        "source_city": match.get("source_city") or None,
    }
    if first_batting:
        payload["first_innings_batting_team"] = first_batting
    if toss_winner and toss_decision:
        payload["toss_winner"] = toss_winner
        payload["toss_decision"] = toss_decision
    return payload


def enrich(matches):
    out = []
    for match in matches:
        item = dict(match)
        payload = _candidate_payload(item)
        if payload is None:
            item["candidate_prediction"] = {
                "status": "unavailable",
                "reason": "Strict match identity is incomplete or this match format is unsupported."
            }
        else:
            try:
                item["candidate_prediction"] = predict_candidate_match(payload)
            except (ValueError, FileNotFoundError) as exc:
                item["candidate_prediction"] = {"status": "unavailable", "reason": str(exc)}
            except Exception as exc:
                print("candidate prediction error:", str(exc)[:180])
                item["candidate_prediction"] = {
                    "status": "unavailable",
                    "reason": "Candidate prediction could not be calculated."
                }
        out.append(item)
    return out


def track_accuracy(live_list, upcoming_list, finished_list):
    log = load_log()
    changed = False

    def pick_candidate_winner(match):
        prediction = match.get("candidate_prediction") or {}
        winner = prediction.get("winner_pre_toss") or {}
        if not winner.get("available"):
            return None
        p1 = float(winner.get("team1_win_probability_pct", 50.0))
        p2 = float(winner.get("team2_win_probability_pct", 50.0))
        return (match["team1"], p1) if p1 >= p2 else (match["team2"], p2)

    for match in upcoming_list + live_list:
        mid = str(match["id"])
        picked = pick_candidate_winner(match)
        if mid not in log and picked:
            name, probability = picked
            log[mid] = {"team1": match["team1"], "team2": match["team2"],
                "predicted_winner": name, "predicted_prob": round(probability, 2),
                "actual_winner": None, "status": "pending"}
            changed = True

    for match in finished_list:
        mid = str(match["id"])
        actual = detect_actual_winner(match)
        if actual is None:
            continue
        if mid not in log:
            picked = pick_candidate_winner(match)
            if not picked:
                continue
            name, probability = picked
            log[mid] = {"team1": match["team1"], "team2": match["team2"],
                "predicted_winner": name, "predicted_prob": round(probability, 2),
                "actual_winner": actual, "status": "correct" if name == actual else "wrong"}
            changed = True
        elif log[mid].get("status") == "pending":
            predicted = log[mid].get("predicted_winner")
            log[mid]["actual_winner"] = actual
            log[mid]["status"] = "correct" if predicted == actual else "wrong"
            changed = True

    if changed:
        save_log(log)
    correct = sum(1 for value in log.values() if value.get("status") == "correct")
    wrong = sum(1 for value in log.values() if value.get("status") == "wrong")
    total = correct + wrong
    return {"correct": correct, "wrong": wrong, "total": total,
        "pct": round(correct / total * 100.0, 1) if total else 0.0,
        "pending": sum(1 for value in log.values() if value.get("status") == "pending")}


@app.get("/", response_class=HTMLResponse)
@app.get("/ui", response_class=HTMLResponse)
def serve_ui():
    return HTMLResponse(content=UI_HTML)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/matches")
def matches():
    all_m = fetch_all_matches()
    live_list = enrich([m for m in all_m if m.get("category") == "live"])
    upcoming_list = enrich([m for m in all_m if m.get("category") == "upcoming"])
    finished_list = enrich([m for m in all_m if m.get("category") == "finished"])

    accuracy = track_accuracy(live_list, upcoming_list, finished_list)

    return {
        "ai_accuracy": accuracy,
        "tabs": {
            "live": live_list,
            "upcoming": upcoming_list,
            "finished": finished_list
        },
        "counts": {
            "live": len(live_list),
            "upcoming": len(upcoming_list),
            "finished": len(finished_list)
        },
        "debug": get_debug()
    }


@app.get("/live")
def live_only():
    all_m = fetch_all_matches()
    live_list = enrich([m for m in all_m if m.get("category") == "live"])
    return {"count": len(live_list), "matches": live_list}



@app.post("/candidate/predict")
def candidate_predict(request: CandidateMatchRequest):
    try:
        return predict_candidate_match(request.dict(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/candidate/checkpoint")
def candidate_checkpoint(request: CandidateCheckpointRequest):
    try:
        return predict_candidate_checkpoint(request.dict(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/predict")
def predict(
    team1: str,
    team2: str,
    format_type: str = "T20",
    venue: str = "default",
    toss_winner: str = None,
    toss_decision: str = None,
    first_innings_batting_team: str = None,
    h2h_team1_wins: int = 5,
    h2h_total: int = 10,
    form_team1_wins: int = 3,
    form_team2_wins: int = 2
):
    return calculate_prediction(
        team1=team1, team2=team2, format_type=format_type, venue=venue,
        toss_winner=toss_winner, toss_decision=toss_decision,
        first_innings_batting_team=first_innings_batting_team,
        h2h_team1_wins=h2h_team1_wins, h2h_total=h2h_total,
        form_team1_wins=form_team1_wins, form_team2_wins=form_team2_wins
    )


@app.get("/project")
def project(
    format_type: str = "T20",
    current_overs: float = 6.0,
    current_runs: int = 50,
    current_wickets: int = 2,
    team_strength: float = 82,
    venue: str = "sharjah",
    target: int = None,
    current_balls: int = None,
    batting_team: str = "Batting Team",
    bowling_team: str = "Bowling Team",
    chasing_team: str = None
):
    if target is not None and chasing_team:
        batting_team = chasing_team

    str_val = team_strength
    if batting_team and batting_team != "Batting Team":
        str_val = get_strength(batting_team, format_type)

    return project_from_current_state(
        format_type=format_type,
        current_overs=current_overs,
        current_runs=current_runs,
        current_wickets=current_wickets,
        team_strength=str_val,
        venue=venue,
        target=target,
        current_balls=current_balls,
        batting_team=batting_team,
        bowling_team=bowling_team,
        chasing_team_strength=str_val
    )
