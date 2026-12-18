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
