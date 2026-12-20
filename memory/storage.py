import json
import os
import tempfile
from pathlib import Path

MEMORY_FILE = Path(__file__).parent / "data.json"


def load_memory():
    if not MEMORY_FILE.exists():
        return {}

    try:
        with MEMORY_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Memory file contains invalid JSON: {MEMORY_FILE}"
        ) from error

    if not isinstance(data, dict):
        raise RuntimeError(
            f"Memory file must contain a JSON object: {MEMORY_FILE}"
        )

    return data


def save_memory(data):
    if not isinstance(data, dict):
        raise TypeError("Memory data must be a dictionary")

    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=MEMORY_FILE.parent,
            prefix=f".{MEMORY_FILE.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())

        os.replace(temporary_path, MEMORY_FILE)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def remember(key, value):
    data = load_memory()
    data[key] = value
    save_memory(data)


def recall(key, default=None):
    data = load_memory()
    return data.get(key, default)
