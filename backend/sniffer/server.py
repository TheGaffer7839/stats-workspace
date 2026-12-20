"""The sniffer as a small service on 127.0.0.1:8700. It runs beside the dig and never changes it.

    DIG_PATH=<research worktree>/backend  python -m uvicorn --app-dir backend/sniffer server:app --port 8700
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import OrderedDict

os.environ.setdefault("DIG_LLM_PARALLEL", "4")          # the dig keeps its 6 of the account's 10 calls at a time
DIG_PATH = os.environ["DIG_PATH"]
sys.path.insert(0, DIG_PATH)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(DIG_PATH, ".env"))             # keys stay on the box, never printed

from fastapi import FastAPI, HTTPException  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from sniffer import Sniff, norm  # noqa: E402

HOURLY = int(os.getenv("SNIFF_HOURLY", "30"))
TOGETHER = 2
KEEP = 60

app = FastAPI(title="Breakpoint sniffer")
_sniffs: "OrderedDict[str, Sniff]" = OrderedDict()
_started: list[float] = []
_lock = threading.Lock()


class Ask(BaseModel):
    claim: str = Field(min_length=3, max_length=400)


@app.post("/sniff")
def sniff(ask: Ask) -> dict:
    """Start sniffing around a claim, or return what is already known about it. Call again to follow progress."""
    claim = ask.claim.strip()
    key = norm(claim).replace(".", "")
    if not key:
        raise HTTPException(422, "Nothing to sniff around.")
    with _lock:
        known = _sniffs.get(key)
        if known and not (known.state == "done" and not known.shown and time.monotonic() - known.t0 > 600):
            return known.view()
        now = time.monotonic()
        _started[:] = [t for t in _started if now - t < 3600]
        if sum(s.state != "done" for s in _sniffs.values()) >= TOGETHER:
            return {"state": "waiting", "finds": 0, "suggestions": []}
        if len(_started) >= HOURLY:
            return {"state": "done", "finds": 0, "suggestions": []}
        _started.append(now)
        job = _sniffs[key] = Sniff(claim)
        while len(_sniffs) > KEEP:
            _sniffs.popitem(last=False)
    threading.Thread(target=_run, args=(job,), daemon=True).start()
    return job.view()


def _run(job: Sniff) -> None:
    job.run()
    print(f"sniff '{job.claim[:80]}'", *job.notes, sep="\n  ", flush=True)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
