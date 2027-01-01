"""Render data-only service for Cricket Guru AI.

Prediction inference is intentionally not imported or executed in this process.
GitHub Actions consumes this endpoint and runs the existing trained candidate
models on its own runner.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from scraper import fetch_all_matches, get_debug

app = FastAPI(title="Cricket Guru AI Data Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/matches")
def matches():
    all_matches = fetch_all_matches()
    live = [match for match in all_matches if match.get("category") == "live"]
    upcoming = [match for match in all_matches if match.get("category") == "upcoming"]
    finished = [match for match in all_matches if match.get("category") == "finished"]
    return {
        "tabs": {
            "live": live,
            "upcoming": upcoming,
            "finished": finished,
        },
        "counts": {
            "live": len(live),
            "upcoming": len(upcoming),
            "finished": len(finished),
        },
        "debug": get_debug(),
    }


@app.get("/live")
def live_only():
    live = [match for match in fetch_all_matches() if match.get("category") == "live"]
    return {"count": len(live), "matches": live}

@app.post("/predict")
def predict(payload: dict):
    """Run the existing trained candidate models for a user-requested match refresh."""
    from candidate_runtime import predict_match

    try:
        return predict_match(payload)
    except (ValueError, FileNotFoundError) as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Candidate prediction is temporarily unavailable.") from exc


@app.post("/checkpoint")
def checkpoint(payload: dict):
    """Run the existing checkpoint models for a manually supplied score state."""
    from candidate_runtime import predict_checkpoint

    try:
        return predict_checkpoint(payload)
    except (ValueError, FileNotFoundError) as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Checkpoint prediction is temporarily unavailable.") from exc

