from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from scraper import fetch_all_matches, get_debug
from model import calculate_prediction, project_from_current_state, get_strength
from ui import UI_HTML

app = FastAPI(title="Cricket Guru AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def enrich(matches):
    out = []
    for m in matches:
        pred = calculate_prediction(
            team1=m["team1"],
            team2=m["team2"],
            format_type=m["format"] or "T20",
            venue=m["venue"] or "default"
        )
        mc = dict(m)
        mc["auto_prediction"] = pred
        out.append(mc)
    return out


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

    return {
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


@app.get("/predict")
def predict(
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
    return calculate_prediction(
        team1=team1,
        team2=team2,
        format_type=format_type,
        venue=venue,
        toss_winner=toss_winner,
        toss_decision=toss_decision,
        h2h_team1_wins=h2h_team1_wins,
        h2h_total=h2h_total,
        form_team1_wins=form_team1_wins,
        form_team2_wins=form_team2_wins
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
    str_val = team_strength
    if chasing_team:
        str_val = get_strength(chasing_team, format_type)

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
