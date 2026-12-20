"""Opt-in timing for the brain. No request, response or credential contents."""
import contextvars
import functools
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

_current = contextvars.ContextVar("brain_stage", default=None)


class TracedPool(ThreadPoolExecutor):
    def submit(self, fn, /, *args, **kwargs):
        if _current.get() is None:
            return super().submit(fn, *args, **kwargs)
        return super().submit(contextvars.copy_context().run, fn, *args, **kwargs)


def model_event(usage=None):
    """One event before sending, a second for usage on success."""
    frame = _current.get()
    while frame:
        with frame["lock"]:
            stats = frame["stats"]
            if usage is None:
                stats["calls"] += 1
            else:
                for key in ("prompt_tokens", "completion_tokens"):
                    if isinstance(usage.get(key), int):
                        stats[key] = stats.get(key, 0) + usage[key]
        frame = frame["parent"]


def timed(name):
    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if os.getenv("BRAIN_TIMINGS") != "1":
                return fn(*args, **kwargs)
            parent = _current.get()
            trace = parent["trace"] if parent else uuid4().hex
            start = time.monotonic()
            stats = dict(stage=name, trace=trace, calls=0, start=round(start, 4))
            frame = dict(stats=stats, parent=parent, trace=trace, lock=threading.Lock())
            token = _current.set(frame)
            try:
                return fn(*args, **kwargs)
            finally:
                _current.reset(token)
                with frame["lock"]:
                    stats["seconds"] = round(time.monotonic() - start, 4)
                    logging.getLogger("uvicorn.error").info("TIMING %s", json.dumps(stats))
        return wrapper
    return decorate
