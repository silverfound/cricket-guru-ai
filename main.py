from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from scraper import fetch_live_matches, get_debug
from model import calculate_prediction, project_from_current_state

app = FastAPI(title="Cricket Guru AI Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {"status": "ok", "message": "Cricket Guru AI backend is running"}

@app.get("/health")
def health():
    return {"status": "healthy"}

@app.get("/live")
def live_matches():
    matches = fetch_live_matches()
    return {"count": len(matches), "matches": matches, "debug": get_debug()}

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
    target: int = None
):
    return project_from_current_state(
        format_type=format_type,
        current_overs=current_overs,
        current_runs=current_runs,
        current_wickets=current_wickets,
        team_strength=team_strength,
        venue=venue,
        target=target
    )

@app.get("/demo")
def demo():
    # 1. Pre-match prediction example: Pakistan vs India T20 at Sharjah
    pre = calculate_prediction(
        team1="Pakistan",
        team2="India",
        format_type="T20",
        venue="Sharjah",
        toss_winner="India",
        toss_decision="bowl",
        h2h_team1_wins=3,
        h2h_total=10,
        form_team1_wins=3,
        form_team2_wins=4
    )
    # 2. Mid-innings re-forecast example: Pakistan 50/1 in 6 overs
    mid = project_from_current_state(
        format_type="T20",
        current_overs=6.0,
        current_runs=50,
        current_wickets=1,
        team_strength=82,
        venue="Sharjah"
    )
    # 3. Chase example: Target 170, after 6 overs 40/2
    chase = project_from_current_state(
        format_type="T20",
        current_overs=6.0,
        current_runs=40,
        current_wickets=2,
        team_strength=92,
        venue="Sharjah",
        target=170
    )
    return {"pre_match": pre, "mid_innings": mid, "second_innings_chase": chase}
