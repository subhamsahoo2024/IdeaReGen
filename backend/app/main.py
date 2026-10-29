from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Initialize system warning filters and environment configurations early
import app.core.warnings_filter  # noqa: F401

from app.db.database import init_db
from app.api import api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Application startup: initialize database schema
    await init_db()
    yield
    # Application shutdown cleanup (if any)


app = FastAPI(
    title="IdeaReGen - Ideate, Research, Generate API",
    description="IdeaReGen - Ideate, Research, Generate: Local AI Research Workbench backend for college students & innovation labs.",
    version="0.2.0",
    lifespan=lifespan,
)

# CORS configuration for desktop Tauri app and Vite local development
origins = [
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "tauri://localhost",
    "https://tauri.localhost",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Healthcheck endpoint
@app.get("/health", tags=["system"], summary="Health check endpoint")
async def health_check():
    return {"status": "ok"}


# Include aggregated API routes (/api/projects, /api/projects/{id}/artifacts, etc.)
app.include_router(api_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
