"""Explicit one-task runner. Not installed or started as a background service."""
import argparse
import json
from pathlib import Path

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from backend.config import AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH


def open_task_store(path, memory_db, legacy_json):
    queue = Path(path)
    for protected in (Path(memory_db), Path(legacy_json)):
        if queue.resolve() == protected.resolve() or (
            queue.exists() and protected.exists() and queue.samefile(protected)
        ):
            raise ValueError("AGENT database must be separate from MEMORY data")
    return TaskStore(queue)


def owner_registry():
    # Delay import until a memory tool actually runs; retain the API guard and
    # fixed owner profile. No caller-supplied profile or raw SQL is accepted.
    def search_count(query):
        from backend.main import get_memory_store, MEMORY_PROFILE_ID
        return len(get_memory_store().search_items(MEMORY_PROFILE_ID, query, include_shared=False, limit=100))
    return ToolRegistry(search_count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", required=True, help="Run at most one due task")
    args = parser.parse_args()
    task = open_task_store(AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH).run_one(owner_registry())
    # Only emit state/id, never private arguments or results into process logs.
    print(json.dumps({"task_id": task["id"], "status": task["status"]} if task else {"status": "idle"}))


if __name__ == "__main__":
    main()
