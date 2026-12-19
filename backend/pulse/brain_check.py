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
        honest = str(answer.get("line") or answer.get("answer")
                     or answer.get("message") or "")[:300]
        if status != "answered":
            return False, honest, f"brain status {status!r}"
        rows = (answer.get("table") or {}).get("rows") or answer.get("rows") or []
        if not rows:
            return False, honest or "", "answered but no data rows"
        return True, str(answer.get("line") or "")[:300], "answered with data rows"
    except Exception as exc:  # a brain failure drops the topic, it never crashes the run
        return False, "", f"{type(exc).__name__}: {str(exc)[:120]}"
