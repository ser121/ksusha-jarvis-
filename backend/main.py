
from fastapi import FastAPI

app = FastAPI(
    title="Ksyusha K-01",
    description="Personal AI Assistant",
    version="0.1.0"
)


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
