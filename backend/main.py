from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from memory.manager import (
    add_memory,
    get_memory,
    get_all_memory,
    delete_memory
)

app = FastAPI(
    title="Ksyusha K-01",
    description="Personal AI Assistant",
    version="0.2.0"
)


class MemoryRequest(BaseModel):
    key: str
    value: str = ""


@app.get("/")
def home():
    return {
        "assistant": "Ksyusha",
        "status": "online",
        "version": "K-01"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "assistant": "Ksyusha K-01"
    }


@app.post("/memory")
def create_memory(request: MemoryRequest):
    return add_memory(request.key, request.value)


@app.get("/memory/{key}")
def read_memory(key: str):
    value = get_memory(key)

    if value is None:
        raise HTTPException(status_code=404, detail="Memory not found")

    return {"key": key, "value": value}


@app.get("/memory")
def list_memory():
    return get_all_memory()


@app.delete("/memory/{key}")
def remove_memory(key: str):
    if not delete_memory(key):
        raise HTTPException(status_code=404, detail="Memory not found")

    return {"status": "deleted", "key": key}
