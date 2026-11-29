from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agents.api import AgentDemoState, agents_router
from app.data import load_sector_data
from app.routes import DemoState, router

# Serve only the precomputed demo files; backend/data/raw/ (offline downloads) stays private.
KHERSON_DIR = Path(__file__).resolve().parent.parent / "data" / "kherson"
KHERSON_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    sector_data = load_sector_data(KHERSON_DIR)
    demo_state = DemoState(sector_data)
    application.state.sector_data = sector_data
    application.state.demo_state = demo_state
    application.state.agent_state = AgentDemoState(sector_data, demo_state)
    yield


app = FastAPI(
    title="LIFELINE EU Operator Console API",
    description="Space-enabled crisis response and civil resilience (Kherson sector)",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/static/kherson", StaticFiles(directory=KHERSON_DIR), name="static")
app.include_router(router)
app.include_router(agents_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

import os
from fastapi.responses import FileResponse

if os.path.exists("frontend/dist"):
    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        file_path = os.path.join("frontend/dist", full_path)
        if full_path and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse("frontend/dist/index.html")
