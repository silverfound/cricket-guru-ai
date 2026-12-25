from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from scraper import fetch_live_matches

app = FastAPI(title="Cricket Guru AI Backend")

# CORS allow karo taake APK/Web UI connect kar sake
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
    return {
        "count": len(matches),
        "matches": matches
    }
