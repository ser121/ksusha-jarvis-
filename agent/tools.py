"""Small explicit read-only tools registry; no network, shell or model-driven tool calls."""
from datetime import datetime, timezone
from typing import Callable


class ToolRegistry:
    def __init__(self, search_count: Callable[[str], int] | None = None):
        self._search_count = search_count

    def catalog(self) -> list[dict]:
        return [
            {"name": "clock.now", "description": "Current UTC time", "arguments": {}, "risk": "read_only"},
            {"name": "memory.search_count", "description": "Count matching active owner-memory items (up to 100)",
             "arguments": {"query": "nonempty string (1–160 characters)"}, "risk": "read_only"},
        ]

    def validate(self, name: str, arguments: dict) -> dict:
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object")
        if name == "clock.now":
            if arguments:
                raise ValueError("clock.now accepts no arguments")
            return {}
        if name == "memory.search_count":
            if set(arguments) != {"query"} or not isinstance(arguments["query"], str):
                raise ValueError("memory.search_count requires only a query string")
            query = arguments["query"].strip()
            if not 1 <= len(query) <= 160:
                raise ValueError("Query length must be 1–160 characters")
            return {"query": query}
        raise ValueError("Tool is not permitted")

    def execute(self, name: str, arguments: dict) -> dict:
        args = self.validate(name, arguments)
        if name == "clock.now":
            return {"utc": datetime.now(timezone.utc).isoformat()}
        if self._search_count is None:
            raise RuntimeError("Memory search is not configured")
        count = self._search_count(args["query"])
        if type(count) is not int or not 0 <= count <= 100:
            raise RuntimeError("Invalid memory count")
        return {"count": count, "limit": 100, "may_have_more": count == 100}
