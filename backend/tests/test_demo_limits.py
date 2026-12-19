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


class FakeChat:
    """Extraction-shaped completion; the model copies cells, Python reads numbers."""

    def complete(self, messages, max_tokens=None):
        return (
            '{"columns":[{"name":"day","kind":"category"},'
            '{"name":"steps","kind":"quantity"}],'
            '"rows":[{"day":"mon","steps":"100"},{"day":"tue","steps":"120"}]}'
        )


CSV = b"group,value,x,y,pre,post\nA,1,1,2,2,4\nA,2,2,3,4,8\nA,3,3,5,5,3\nA,4,4,4,7,7\nB,5,5,8,6,9\nB,6,6,7,5,6\nB,7,7,6,3,4\nB,100,8,9,9,12\nB,,9,11,7,8\n"


def _lab_app(tmp_path, hourly):
    from registry import METHODS

    def make():
        from fastapi.testclient import TestClient

        return TestClient(create_app(tmp_path / "lab.sqlite3", llm_client=FakeChat()))

    client = make()

    def run_welch(dataset_id):
        roles = METHODS["welch_t"].required_roles
        return client.post(
            "/runs",
            json={
                "dataset_id": dataset_id,
                "method": "welch_t",
                "question": "Compare groups",
                "params": {},
                "design": {
                    "sampling": "independent",
                    "confirmed": True,
                    "variables": [{"name": r, "role": r} for r in roles],
                },
            },
        )

    return client, run_welch


def test_demo_mode_lab_routes_open(monkeypatch, tmp_path):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "50")
    client, run_welch = _lab_app(tmp_path, "50")

    # Deterministic reads are free
    assert client.get("/methods").status_code == 200
    assert client.get("/docs").status_code == 403

    # Upload -> run -> read back, all deterministic (no LLM, no network)
    ds = client.post("/datasets", files={"file": ("t.csv", CSV)})
    assert ds.status_code == 200, ds.text
    run = run_welch(ds.json()["dataset_id"])
    assert run.status_code == 200, run.text
    rid = run.json()["id"]
    assert client.get(f"/runs/{rid}").status_code == 200
    assert client.get(f"/sessions/{ds.json()['session_id']}/history").status_code == 200

    # Plain-text entry needs only the LLM step; confirm is deterministic
    prev = client.post(
        "/datasets/from-text",
        json={"text": "I took 100 steps on Monday and 120 steps on Tuesday."},
    )
    assert prev.status_code == 200, prev.text
    body = prev.json()
    assert body["status"] in ("ok", "needs_review")
    confirm = client.post(f"/datasets/from-text/{body['preview_id']}/confirm")
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["source"] == "text"

    # Paid shopping stays disabled even with the lab open
    assert client.post("/evidence/shopping", json={}).status_code == 403


def test_demo_mode_llm_routes_degrade_without_key(monkeypatch, tmp_path):
    """Without LLM_* configured the LLM routes 502 with the setup hint, not 403.

    Set the variables to empty instead of deleting them: Client() calls
    load_dotenv(backend/.env), which refills *missing* variables from the
    .env file, so deletion does not keep a configured .env out.
    """
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "")
    client = TestClient(create_app(tmp_path / "nokey.sqlite3"))
    res = client.post(
        "/datasets/from-text", json={"text": "I took 100 steps on Monday."}
    )
    assert res.status_code == 502, res.text
    assert "LLM_BASE_URL" in res.text


def test_demo_mode_body_caps(monkeypatch, tmp_path):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "50")
    client, _ = _lab_app(tmp_path, "50")

    # JSON APIs keep the 16 KB cap...
    big = client.post("/datasets/from-text", json={"text": "x" * 20000})
    assert big.status_code == 413
    # ...but CSV uploads are exempt (the route itself enforces its 10 MiB cap)
    csv = b"a,b\n" + b"1,2\n" * 5000
    assert client.post("/datasets", files={"file": ("big.csv", csv)}).status_code == 200


def test_demo_mode_quota_covers_lab_writes(monkeypatch, tmp_path):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "3")
    client, run_welch = _lab_app(tmp_path, "3")

    ds = client.post("/datasets", files={"file": ("t.csv", CSV)})
    assert ds.status_code == 200
    prev = client.post(
        "/datasets/from-text", json={"text": "100 steps Monday, 120 Tuesday."}
    )
    assert prev.status_code == 200
    assert run_welch(ds.json()["dataset_id"]).status_code == 200
    # The shared hourly allowance is now spent; local reads stay free
    assert client.get("/methods").status_code == 200
    assert (
        client.post("/datasets", files={"file": ("t2.csv", CSV)}).status_code == 429
    )


def test_streamed_body_limit_and_health_revision(monkeypatch, tmp_path):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_BUILD_REVISION", "a" * 40)
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "10")
    calls = []

    class FakeEvidence:
        def search(self, claim):
            calls.append(claim)
            return {"sources": []}

    client = TestClient(create_app(tmp_path / "stream.sqlite3", monid_client=FakeEvidence()))
    health = client.get("/healthz")
    assert health.json() == {"ok": True, "revision": "a" * 40, "public_demo": True}
    assert health.headers["cache-control"] == "no-store"
    assert client.post("/evidence/search", content=iter([b'{"claim":', b'"test claim"}']),
                       headers={"Content-Type": "application/json"}).status_code == 200
    for headers in ({"Content-Type": "application/json"},
                    {"Content-Type": "application/json", "Content-Length": "1"}):
        response = client.post("/evidence/search", content=iter([b"x" * 9000, b"x" * 9000]), headers=headers)
        assert response.status_code == 413
    assert client.post("/evidence/search", content=b"{}", headers={"Content-Length": "-1"}).status_code == 400
    assert calls == ["test claim"]
