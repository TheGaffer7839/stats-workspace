"""The dig's model calls: refusals are waited out, stalls are asked again, abandoned calls never run."""
import io
import json
import threading
import time
import urllib.error

import pytest

from dig import llm


def reply(value):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(value)}}]}).encode())


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(llm, "_config", lambda: ("http://x", "k", "m"))
    monkeypatch.setattr(llm, "_SLOTS", threading.BoundedSemaphore(1))


def test_busy_is_waited_out(monkeypatch):
    calls = []

    def urlopen(req, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError("u", 429, "busy", {}, None)
        return reply({"ok": 1})
    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)
    assert llm.ask("s", {}, 100, 15) == {"ok": 1} and len(calls) == 3


def test_abandoned_call_does_not_take_a_slot_later(monkeypatch):
    calls = []
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: calls.append(1) or reply({}))
    llm._SLOTS.acquire()
    with pytest.raises(llm.DigModelError):
        llm.ask("s", {}, 100, 1)
    llm._SLOTS.release()
    time.sleep(0.3)
    assert not calls
