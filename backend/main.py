
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import sys
from pathlib import Path

# Project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))

# AI configuration
from backend.config import (
    AI_API_KEY,
    AI_BASE_URL,
    AI_MODEL,
    ai_is_configured,
)

# Memory management
from memory.manager import (
    add_memory,
    get_memory,
    get_all_memory,
    delete_memory,
)

app = FastAPI(
    title="Ksyusha K-01",
    description="Personal AI Assistant",
    version="0.3.0"
)


class MemoryRequest(BaseModel):
    key: str
    value: str = ""


@app.get("/")
def home():
    return {
        "assistant": "Ksyusha",
        "status": "online",
        "version": "K-01",
        "ai_configured": ai_is_configured()
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "assistant": "Ksyusha K-01"
    }


@app.get("/ai/status")
def ai_status():
    return {
        "configured": ai_is_configured(),
        "model": AI_MODEL if ai_is_configured() else None
    }


@app.post("/memory")
def create_memory(request: MemoryRequest):
    return add_memory(request.key, request.value)


@app.get("/memory/{key}")
def read_memory(key: str):
    value = get_memory(key)

    if value is None:
        raise HTTPException(
            status_code=404,
            detail="Memory not found"
        )

    return {"key": key, "value": value}


@app.get("/memory")
def list_memory():
    return get_all_memory()


@app.delete("/memory/{key}")
def remove_memory(key: str):
    if not delete_memory(key):
        raise HTTPException(
            status_code=404,
            detail="Memory not found"
        )

    return {"status": "deleted", "key": key}
