
import json
import urllib.request
import urllib.error

from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import (
    AI_API_KEY,
    AI_BASE_URL,
    AI_MODEL,
    ai_is_configured,
)

from memory.manager import (
    add_memory,
    get_memory,
    get_all_memory,
    delete_memory,
)


app = FastAPI(
    title="Ksyusha K-01",
    description="Personal AI Assistant",
    version="0.3.0",
)


# ---------- MODELS ----------

class MemoryRequest(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    value: str = Field(default="", max_length=10000)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)
    history: list[ChatMessage] = Field(default_factory=list)


# ---------- HOME ----------

@app.get("/")
def home():
    return {
        "assistant": "Ksyusha",
        "status": "online",
        "version": "K-01",
    }


# ---------- HEALTH ----------

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "assistant": "Ksyusha K-01",
        "ai_configured": ai_is_configured(),
    }


# ---------- AI CHAT ----------

@app.post("/chat")
def chat(request: ChatRequest):

    if not ai_is_configured():
        raise HTTPException(
            status_code=503,
            detail="AI is not configured. Check API settings."
        )

    messages = [
        {
            "role": "system",
            "content": (
                "Ты Ксюша K-01, персональный искусственный "
                "интеллектуальный помощник. "
                "Общайся на русском языке, если пользователь "
                "не попросил другой язык. "
                "Отвечай естественно, понятно и по существу. "
                "Не выдумывай факты."
            ),
        }
    ]

    messages.extend([
        {
            "role": item.role,
            "content": item.content,
        }
        for item in request.history[-20:]
    ])

    messages.append({
        "role": "user",
        "content": request.message,
    })

    payload = {
        "model": AI_MODEL,
        "messages": messages,
        "temperature": 0.7,
    }

    url = AI_BASE_URL.rstrip("/") + "/chat/completions"

    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AI_API_KEY}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))

        answer = result["choices"][0]["message"]["content"]

        if not isinstance(answer, str):
            raise ValueError("Unexpected AI response format")

        return {
            "assistant": "Ksyusha K-01",
            "answer": answer,
            "model": AI_MODEL,
            "status": "success",
        }

    except urllib.error.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=f"AI provider returned HTTP {error.code}"
        )

    except urllib.error.URLError:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to AI provider"
        )

    except (KeyError, IndexError, ValueError, json.JSONDecodeError):
        raise HTTPException(
            status_code=502,
            detail="Invalid response from AI provider"
        )


# ---------- MEMORY: CREATE ----------

@app.post("/memory")
def create_memory(request: MemoryRequest):
    return add_memory(request.key, request.value)


# ---------- MEMORY: READ ONE ----------

@app.get("/memory/{key}")
def read_memory(key: str):
    value = get_memory(key)

    if value is None:
        raise HTTPException(
            status_code=404,
            detail="Memory not found"
        )

    return {
        "key": key,
        "value": value,
    }


# ---------- MEMORY: READ ALL ----------

@app.get("/memory")
def list_memory():
    return get_all_memory()


# ---------- MEMORY: DELETE ----------

@app.delete("/memory/{key}")
def remove_memory(key: str):

    if not delete_memory(key):
        raise HTTPException(
            status_code=404,
            detail="Memory not found"
        )

    return {
        "status": "deleted",
        "key": key,
    }
