"""The release smoke must catch incomplete answers and run offline safely."""
import pytest
from fastapi.testclient import TestClient

from api import create_app
from scripts import judge_smoke as smoke


class NoModel:
    def complete(self, *args, **kwargs):
        raise AssertionError("offline smoke must not call a model")


def no_net(url):
    raise AssertionError(f"offline smoke attempted network: {url}")


def test_offline_smoke_in_public_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    client = TestClient(create_app(tmp_path / "smoke.sqlite3", llm_client=NoModel(), http_client=no_net))

    def ask(path, payload=None, *, base):
        assert base == smoke.FRONTEND + "/api/backend"
        response = client.get(path) if payload is None else client.post(path, json=payload)
        response.raise_for_status()
        return response.json(), 0

    monkeypatch.setattr(smoke, "request", ask)
    assert smoke.main(["--via-frontend"]) == 0


def test_live_missing_is_failure_but_unanswerable_missing_passes(monkeypatch):
    monkeypatch.setattr(smoke, "request", lambda *a, **kw: ({"ok": True}, 0))
    monkeypatch.setattr(smoke, "adjust", lambda ask: None)
    monkeypatch.setattr(smoke, "run_question", lambda q, ask: ("missing", 0))
    assert smoke.main(["--live", "--case", "television"]) == 1
    assert smoke.main(["--live", "--case", "unanswerable"]) == 0


def test_live_answer_requires_source():
    def ask(path, payload):
        data = {"/brain/interpret": {"reading": {}},
                "/brain/source": {"source_id": "test"},
                "/brain/answer": {"status": "answered", "line": "A fact."}}
        return data[path], 0

    with pytest.raises(AssertionError, match="source URL"):
        smoke.run_question("test", ask)


@pytest.mark.parametrize("url", ["http://example.com", "https://u:p@example.com",
                                  "https://example.com/path", "https://example.com?key=x"])
def test_reject_non_origin(url):
    with pytest.raises(smoke.argparse.ArgumentTypeError):
        smoke.origin(url)


def test_public_origin(monkeypatch):
    def ask(path, payload=None, *, base):
        assert base == "https://example.com/api/backend"
        return {"ok": True}, 0

    monkeypatch.setattr(smoke, "request", ask)
    monkeypatch.setattr(smoke, "adjust", lambda ask: None)
    assert smoke.main(["--base-url", "https://example.com/"]) == 0

def test_direct_clarification_stops_without_retrieval():
    def ask(path, payload):
        assert path == "/brain/interpret"
        assert payload["answer_first"] is True
        return {"answer": {"status": "answered", "kind": "clarify", "line": "Which place?"}}, 1
    assert smoke.run_question("test", ask) == ("stopped", 1)


def test_smoke_keeps_decision_id_and_rejects_proxy():
    def ask(path, payload):
        if path == "/brain/interpret":
            return {"reading": {}, "decision_id": "decision"}, 1
        if path == "/brain/source":
            assert payload["decision_id"] == "decision"
            return {"source_id": "source"}, 2
        assert payload == {"source_id": "source"}
        return {"status": "answered", "line": "Closest available measure — 4",
                "source": {"url": "https://example.org"}}, 3
    with pytest.raises(AssertionError, match="proxy"):
        smoke.run_question("test", ask)


def test_live_gate_rejects_answer_after_browser_deadline(monkeypatch):
    monkeypatch.setattr(smoke, "request", lambda *a, **kw: ({"ok": True}, 0))
    monkeypatch.setattr(smoke, "adjust", lambda ask: None)
    monkeypatch.setattr(smoke, "run_question", lambda q, ask: ("answered", 76))
    assert smoke.main(["--live", "--case", "television"]) == 1


@pytest.mark.parametrize("mismatch", [None, "frontend", "backend", "guard"])
def test_release_revision_gate(monkeypatch, mismatch):
    sha = "a" * 40
    called = []

    def ask(path, payload=None, *, base):
        name = "frontend" if path == "/api/release" else "backend"
        assert base == smoke.FRONTEND + ("/api/backend" if name == "backend" else "")
        return {"ok": True, "revision": "b" * 40 if mismatch == name else sha,
                "public_demo": not (mismatch == "guard" and name == "frontend")}, 0

    monkeypatch.setattr(smoke, "request", ask)
    monkeypatch.setattr(smoke, "adjust", lambda ask: called.append(True))
    assert smoke.main(["--via-frontend", "--revision", sha]) == int(mismatch is not None)
    assert bool(called) == (mismatch is None)
