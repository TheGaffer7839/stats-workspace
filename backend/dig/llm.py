"""The dig's own model (DeepSeek by default), separate from the brain's interpret model.

Config: DIG_LLM_BASE_URL, DIG_LLM_API_KEY, DIG_LLM_MODEL. Falls back to LLM_BASE_URL / LLM_API_KEY
for the provider, and to ~/.config/breakpoint/llm.key on a developer machine. The key is never logged.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1017"
DEFAULT_BASE = "https://api.fortytwo.network/v1"


class DigModelError(RuntimeError):
    pass


def _config() -> tuple[str, str, str]:
    base = os.getenv("DIG_LLM_BASE_URL") or os.getenv("LLM_BASE_URL") or DEFAULT_BASE
    key = os.getenv("DIG_LLM_API_KEY") or os.getenv("LLM_API_KEY") or ""
    if not key:
        f = Path.home() / ".config" / "breakpoint" / "llm.key"
        key = f.read_text().strip() if f.exists() else ""
    model = os.getenv("DIG_LLM_MODEL") or DEFAULT_MODEL
    if not key:
        raise DigModelError("No dig model key configured (DIG_LLM_API_KEY).")
    return base.rstrip("/"), key, model


def model_name() -> str:
    return os.getenv("DIG_LLM_MODEL") or DEFAULT_MODEL


def ask(system: str, payload: dict, max_tokens: int = 3000, timeout: float = 45) -> dict:
    """One JSON-in, JSON-out call. Retries twice; raises DigModelError on failure."""
    base, key, model = _config()
    body = {"model": model, "response_format": {"type": "json_object"}, "reasoning_effort": "none",
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system + " Reply with one JSON object only."},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)}]}
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.load(r)
            text = (out["choices"][0]["message"].get("content") or "").strip()
            text = re.sub(r"^```(?:json)?|```$", "", text).strip()
            return json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception as exc:  # noqa: BLE001 - retried, then reported
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise DigModelError(f"{type(last).__name__}: {str(last)[:160]}")
