"""Where evidence usually lives: the owner's 50-area source registry plus the gaps 104 names.

These are hints for the model, never a fence: it may search any producer it thinks of.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def registry() -> dict:
    data = json.loads((HERE / "registry.json").read_text())
    extra = json.loads((HERE / "extra_sources.json").read_text())["add_to_routes"]
    for route in data["routes"]:
        route["source_candidates"] = list(route.get("source_candidates") or []) + extra.get(route["id"], [])
    return data


def index() -> list[dict]:
    """One line per area, small enough to show the model every time."""
    return [{"id": r["id"], "area": r["area"], "examples": r.get("examples", "")} for r in registry()["routes"]]


def hints(route_ids: list[str], limit: int = 90) -> list[dict]:
    """The named sources for the chosen areas: name, domain, what to find there, how."""
    wanted = [i.strip().upper() for i in route_ids if isinstance(i, str)]
    out, seen = [], set()
    for rid in wanted:
        route = next((r for r in registry()["routes"] if r["id"] == rid), None)
        if not route:
            continue
        for s in route["source_candidates"]:
            key = s.get("domain") or s["name"]
            if key in seen:
                continue
            seen.add(key)
            out.append({"area": route["area"], "name": s["name"], "domain": s.get("domain") or "",
                        "find": s.get("evidence_scope") or "", "how": s.get("retrieval_modes") or ""})
    return out[:limit]


def rules() -> list[str]:
    return list(registry().get("global_rules") or [])[:14]
