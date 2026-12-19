from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=True)

from .voice_agent import database
from .auth import validate_auth_configuration
from .auth_router import router as auth_router
from .voice_agent.router import router as voice_router
from .farmer_router import router as farmer_router
from .public_router import router as public_router
from .db import verify_schema


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_auth_configuration()
    database.initialize_database()
    verify_schema()
    yield


app = FastAPI(title="KhetKosh Voice Agent API", version="1.0.0", lifespan=lifespan)
origins = [origin.strip() for origin in os.getenv("VOICE_ALLOWED_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000,http://127.0.0.1:8000").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Khetkosh-Signature"],
)
app.include_router(voice_router)
app.include_router(farmer_router)
app.include_router(public_router)
app.include_router(auth_router)


@app.get("/health")
def health() -> dict[str, str]:
    retell_key = os.getenv("RETELL_API_KEY", "")
    return {"status": "ok", "database": "supabase-postgresql", "service": "khetkosh-api",
            "retell_key_type": "private" if retell_key.startswith("key_") else "public-or-missing",
            "retell_agent_configured": "yes" if os.getenv("RETELL_AGENT_ID", "") else "no"}
