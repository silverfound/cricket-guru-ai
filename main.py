from fastapi import FastAPI

app = FastAPI(title="Cricket Guru AI Backend")

@app.get("/")
def root():
    return {"status": "ok", "message": "Cricket Guru AI backend is running"}

@app.get("/health")
def health():
    return {"status": "healthy"}
