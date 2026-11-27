from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

# Serve only the precomputed demo files; backend/data/raw/ (offline downloads) stays private.
KHERSON_DIR = Path(__file__).resolve().parent.parent / "data" / "kherson"
KHERSON_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="AEGIS-EU Operator Console API",
    description="Space-enabled crisis response and civil resilience (Kherson sector)",
    version="0.1.0",
)

app.mount("/static/kherson", StaticFiles(directory=KHERSON_DIR), name="static")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
