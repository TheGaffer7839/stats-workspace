"""Stage 5: the claim through Breakpoint's own brain.

interpret -> source -> answer on the local server. A topic is kept only if
the answer comes back status "answered" with data rows; anything else is
dropped and logged plainly, never repaired.
"""
from __future__ import annotations

import json
import urllib.request


def _post(base_url: str, path: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        base_url + path, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _best_text(answer: dict) -> str:
    """The brain's own words, whatever shape the status comes back in."""
    for key in ("line", "answer", "message", "analysis", "summary"):
        value = answer.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:300]
    # status "analysis": the brain points at a source to check next
    nxt = answer.get("next")
    if isinstance(nxt, dict):
        title = str(nxt.get("title") or "").strip()
        url = str(nxt.get("url") or "").strip()
        if title and url:
            return f"No dataset verdict; the brain points to {title} ({url}) as the source to check."[:300]
        if title or url:
            return f"No dataset verdict; the brain points to {title or url} as the source to check."[:300]
    for key in ("caveats", "tried", "need", "options"):
        value = answer.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:300]
        if isinstance(value, list) and value and isinstance(value[0], str):
            return value[0].strip()[:300]
    return ""


def check(base_url: str, question: str, timeout: float = 100.0) -> tuple[bool, str, str]:
    """(kept, answer_line, detail) for one claim through the full brain."""
    try:
        reading = _post(base_url, "/brain/interpret",
                        {"question": question, "answer_first": False}, timeout)
        if isinstance(reading.get("answer"), dict):
            return False, "", "brain answered upstream without the data pipeline"
        source = _post(base_url, "/brain/source",
                       {"decision_id": reading.get("decision_id"),
                        "question": question,
                        "reading": reading.get("reading") or {}}, timeout)
        answer = _post(base_url, "/brain/answer",
                       {"source_id": source.get("source_id")}, timeout)
        status = answer.get("status")
        # The brain's own words travel with every outcome: when it cannot
        # check the claim, its honest line is the answer, not a blank.
        honest = _best_text(answer)
        if status != "answered":
            return False, honest, f"brain status {status!r}"
        rows = (answer.get("table") or {}).get("rows") or answer.get("rows") or []
        if not rows:
            return False, honest, "answered but no data rows"
        return True, honest, "answered with data rows"
    except Exception as exc:  # a brain failure drops the topic, it never crashes the run
        return False, "", f"{type(exc).__name__}: {str(exc)[:120]}"
