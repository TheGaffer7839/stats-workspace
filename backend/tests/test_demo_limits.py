from fastapi.testclient import TestClient
from api import create_app
from api.demo_limits import DemoQuota


def test_quota_rolling_window():
    now = [0]
    quota = DemoQuota(2, 60, lambda: now[0])
    assert quota.allow() and quota.allow()
    assert not quota.allow()
    now[0] = 60
    assert quota.allow() and quota.allow()
    assert not quota.allow()


def test_demo_mode_route_allowlist_and_quota(monkeypatch, tmp_path):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "2")

    class FakeEvidence:
        def search(self, claim):
            return {"sources": []}

    client = TestClient(create_app(tmp_path / "demo.sqlite3", monid_client=FakeEvidence()))
    assert client.get("/healthz").status_code == 200
    assert client.get("/docs").status_code == 403
    assert client.get("/datasets").status_code == 403
    assert client.post("/evidence/shopping", json={}).status_code == 403
    for _ in range(2):
        assert client.post("/evidence/search", json={"claim": "test claim"}).status_code == 200
    assert client.post("/evidence/search", json={"claim": "test claim"}).status_code == 429
