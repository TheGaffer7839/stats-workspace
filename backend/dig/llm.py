"""The dig's own model (DeepSeek by default), separate from the brain's interpret model.

Config: DIG_LLM_BASE_URL, DIG_LLM_API_KEY, DIG_LLM_MODEL. Falls back to LLM_BASE_URL / LLM_API_KEY
for the provider, and to ~/.config/breakpoint/llm.key on a developer machine. The key is never logged.
"""
from __future__ import annotations

from brain.timing import timed, TracedPool as ThreadPoolExecutor, model_event
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, wait
from pathlib import Path

DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1017"
DEFAULT_BASE = "https://api.fortytwo.network/v1"


_SLOTS = threading.BoundedSemaphore(int(os.getenv("DIG_LLM_PARALLEL", "6")))   # the account allows few active calls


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


@timed("dig_model")
def ask(system: str, payload: dict, max_tokens: int = 3000, timeout: float = 45) -> dict:
    """One JSON-in, JSON-out call. Retries; raises DigModelError on failure."""
    base, key, model = _config()
    body = {"model": model, "response_format": {"type": "json_object"}, "reasoning_effort": "none",
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system + " Reply with one JSON object only."},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)}]}
    over = threading.Event()

    def once(started: list) -> dict:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with _SLOTS:
            if over.is_set():                 # nobody is waiting any more: do not spend a slot on it
                raise TimeoutError("abandoned")
            model_event()
            started.append(time.monotonic())
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.load(r)
                model_event(out.get("usage") or {})
        text = (out["choices"][0]["message"].get("content") or "").strip()
        text = re.sub(r"^```(?:json)?|```$", "", text).strip()
        return json.loads(text[text.find("{"): text.rfind("}") + 1])

    # The provider sometimes stalls one request for half a minute while others take three seconds. If a request
    # has run past a normal time and a slot is free, the same question is asked once more beside it and the
    # first answer wins. Refusals for being too busy are waited out.
    last, end, failures, hedged = None, time.monotonic() + timeout, 0, False
    patience = 6 + max_tokens / 150
    pool = ThreadPoolExecutor(6)
    started: list = []
    running = {pool.submit(once, started)}
    try:
        while time.monotonic() < end:
            done, running = wait(running, timeout=0.5, return_when=FIRST_COMPLETED)
            for j in done:
                if j.exception() is None:
                    return j.result()
                last = j.exception()
            if not running:
                busy = isinstance(last, urllib.error.HTTPError) and last.code == 429
                failures += 0 if busy else 1
                if failures == 3:
                    break
                time.sleep(1 + random.random())
                started = []
                running = {pool.submit(once, started)}
            elif not hedged and started and time.monotonic() - started[0] > patience and _SLOTS._value > 0:
                hedged = True
                running.add(pool.submit(once, []))
    finally:
        over.set()
        pool.shutdown(wait=False, cancel_futures=True)
    raise DigModelError(f"{type(last).__name__}: {str(last)[:160]}" if last else "no answer in time")
