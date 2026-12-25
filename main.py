from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from scraper import fetch_live_matches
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
    return {"count": len(matches), "matches": matches}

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
    current_balls: int = None
):
    return project_from_current_state(
        format_type=format_type,
        current_overs=current_overs,
        current_runs=current_runs,
        current_wickets=current_wickets,
        team_strength=team_strength,
        venue=venue,
        target=target,
        current_balls=current_balls
    )

@app.get("/demo")
def demo():
    # 1. Pre-match T20: Pakistan vs India @ Sharjah
    pre_t20 = calculate_prediction(
        team1="Pakistan", team2="India", format_type="T20", venue="Sharjah",
        toss_winner="India", toss_decision="bowl",
        h2h_team1_wins=3, h2h_total=10, form_team1_wins=3, form_team2_wins=4
    )
    # 2. Pre-match ODI: Australia vs England @ MCG
    pre_odi = calculate_prediction(
        team1="Australia", team2="England", format_type="ODI", venue="MCG",
        toss_winner="England", toss_decision="bat",
        h2h_team1_wins=6, h2h_total=10, form_team1_wins=4, form_team2_wins=3
    )
    # 3. Pre-match Women 100-ball: India Women vs Australia Women @ Wankhede
    pre_100 = calculate_prediction(
        team1="India Women", team2="Australia Women", format_type="100BALL", venue="Wankhede",
        toss_winner="Australia Women", toss_decision="bowl",
        h2h_team1_wins=4, h2h_total=10, form_team1_wins=3, form_team2_wins=4
    )
    # 4. T20 mid-innings: 6 overs 50/1
    mid_t20 = project_from_current_state(
        format_type="T20", current_overs=6.0, current_runs=50, current_wickets=1,
        team_strength=84, venue="Sharjah"
    )
    # 5. T20 chase: target 170, 6 overs 40/2
    chase_t20 = project_from_current_state(
        format_type="T20", current_overs=6.0, current_runs=40, current_wickets=2,
        team_strength=92, venue="Sharjah", target=170
    )
    # 6. ODI mid-innings: 10 overs 60/2
    mid_odi = project_from_current_state(
        format_type="ODI", current_overs=10.0, current_runs=60, current_wickets=2,
        team_strength=88, venue="MCG"
    )
    # 7. 100-ball mid-innings: 25 balls 40/1
    mid_100 = project_from_current_state(
        format_type="100BALL", current_balls=25, current_overs=5.0, current_runs=40, current_wickets=1,
        team_strength=90, venue="Wankhede"
    )
    return {
        "pre_match_t20_pak_vs_ind_sharjah": pre_t20,
        "pre_match_odi_aus_vs_eng_mcg": pre_odi,
        "pre_match_100ball_ind_w_vs_aus_w_wankhede": pre_100,
        "mid_innings_t20_6overs_50_1": mid_t20,
        "second_innings_chase_t20_target_170": chase_t20,
        "mid_innings_odi_10overs_60_2": mid_odi,
        "mid_innings_100ball_25balls_40_1": mid_100
    }
