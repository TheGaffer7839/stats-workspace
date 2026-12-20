import json
import logging

from brain.timing import TracedPool, model_event, timed


def test_request_local_model_usage(monkeypatch, caplog):
    monkeypatch.setenv("BRAIN_TIMINGS", "1")
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    @timed("child")
    def worker():
        model_event()
        model_event({"prompt_tokens": 12, "completion_tokens": 7})
        return "private"

    @timed("parent")
    def route():
        with TracedPool(2) as pool:
            return [f.result() for f in [pool.submit(worker), pool.submit(worker)]]

    assert route() == ["private", "private"]
    assert "private" not in caplog.text
    logs = [json.loads(r.getMessage().split("TIMING ")[1]) for r in caplog.records if "TIMING " in r.getMessage()]
    assert len({r["trace"] for r in logs}) == 1
    assert [r["calls"] for r in logs] == [1, 1, 2]
    assert logs[-1]["completion_tokens"] == 14
    assert logs[-1]["prompt_tokens"] == 24
    assert logs[-1]["seconds"] >= 0
    monkeypatch.delenv("BRAIN_TIMINGS")
    caplog.clear()
    assert worker() == "private"
    assert not caplog.records
