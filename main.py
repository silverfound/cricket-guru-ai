from fastapi import FastAPI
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
    enriched = []
    for m in matches:
        # Har match ke sath automatic model prediction attach karo
        pred = calculate_prediction(
            team1=m["team1"],
            team2=m["team2"],
            format_type=m["format"] or "T20",
            venue=m["venue"] or "default"
        )
        m_copy = dict(m)
        m_copy["auto_prediction"] = pred
        enriched.append(m_copy)
    return {
        "count": len(enriched),
        "matches": enriched,
        "debug": get_debug()
    }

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
        team1=team1, team2=team2, format_type=format_type, venue=venue,
        toss_winner=toss_winner, toss_decision=toss_decision,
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
    current_balls: int = None
):
    return project_from_current_state(
        format_type=format_type, current_overs=current_overs,
        current_runs=current_runs, current_wickets=current_wickets,
        team_strength=team_strength, venue=venue,
        target=target, current_balls=current_balls
    )

@app.get("/demo")
def demo():
    pre_t20 = calculate_prediction(
        team1="Pakistan", team2="India", format_type="T20", venue="Sharjah",
        toss_winner="India", toss_decision="bowl",
        h2h_team1_wins=3, h2h_total=10, form_team1_wins=3, form_team2_wins=4
    )
    mid_t20 = project_from_current_state(
        format_type="T20", current_overs=6.0, current_runs=50, current_wickets=1,
        team_strength=84, venue="Sharjah"
    )
    return {"pre_match": pre_t20, "mid_innings": mid_t20}
