import json
from pathlib import Path

MEMORY_FILE = Path(__file__).parent / "data.json"


def load_memory():
    if not MEMORY_FILE.exists():
        return {}

    with open(MEMORY_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def save_memory(data):
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(MEMORY_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def remember(key, value):
    data = load_memory()
    data[key] = value
    save_memory(data)


def recall(key, default=None):
    data = load_memory()
    return data.get(key, default)
