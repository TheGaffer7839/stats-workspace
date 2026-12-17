import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from api import create_app
from contract import Result
from registry import METHODS

CSV = b"group,value,y\nA,10,1\nA,12,2\nA,14,6\nA,16,4\nB,6,3\nB,8,6\nB,10,2\nB,12,7\nB,14,4\nB,,4\n"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "stats.db")) as c:
        yield c


def upload(c, raw=CSV, **data):
    res = c.post("/datasets", files={"file": ("data.csv", raw)}, data=data)
    assert res.status_code == 200, res.text
    return res.json()


def body(ds, m="welch_t", **changes):
    roles = {
        "welch_t": {"group": "group", "value": "value"},
        "describe": {"value": "value"},
        "pearson": {"x": "value", "y": "y"},
    }[m]
    design = {
        "sampling": "independent",
        "confirmed": True,
        "variables": [{"role": k, "name": v} for k, v in roles.items()],
    }
    return {
        "dataset_id": ds["dataset_id"],
        "question": "Analyze measurements",
        "method": m,
        "design": design | changes,
    }


def post(c, data, path="/runs"):
    response = c.post(path, json=data)
    assert response.status_code == 200, response.text
    return response.json()


def integrity(c, ds):
    return c.get(f"/sessions/{ds['session_id']}/integrity").json()


def test_welch(client):
    ds = upload(client)
    assert ds["profile"]["missing"]["value"] == 1
    r = post(client, body(ds))
    t = r["test"]
    s = r["stats"][0]
    assert [
        round(v, 4)
        for v in (
            s["value"],
            t["statistic"],
            t["df"],
            t["p"],
            s["ci"]["lower"],
            s["ci"]["upper"],
        )
    ] == [3, 1.5667, 6.9808, 0.1613, -1.5304, 7.5304]
    assert r["design"]["groups"] == [{"label": "A", "n": 4}, {"label": "B", "n": 5}]
    assert r["data_issues"]["n_used"] == 9
    assert r["assumptions"][0]["passed"] is None
    assert not {"parent_id", "error"} & r.keys()
    assert "p_adjusted" not in t
    assert r["provenance"]["dataset_hash"] == ds["dataset_hash"]
    assert "schema" in r["data"]["observations"]
    assert client.get("/runs/" + r["id"]).json() == r


def test_history_integrity(client):
    ds = upload(client)
    d = post(client, body(ds, "describe"))
    assert "test" not in d and d["stats"][0]["value"] == 9
    assert integrity(client, ds)["session_test_count"] == 0
    a = post(client, body(ds))
    path = "/runs/" + a["id"] + "/rerun"
    b = post(client, {"params": {"confidence_level": 0.9}}, path)
    assert b["parent_id"] == a["id"] and b["stats"][0]["ci"]["level"] == 0.9
    post(client, {}, path)
    assert integrity(client, ds)["session_test_count"] == 1
    other = upload(client, session_id=ds["session_id"])
    p = post(client, body(other, "pearson"))
    assert p["effect"]["value"] == pytest.approx(p["test"]["statistic"])
    snap = integrity(client, ds)
    assert snap["session_test_count"] == snap["correction_revision"] == 2
    first, last = sorted(snap["tests"], key=lambda x: x["p"])
    assert first["bonferroni"] == pytest.approx(min(1, first["p"] * 2))
    assert first["bh"] == pytest.approx(min(last["p"], first["p"] * 2))
    assert last["bh"] == pytest.approx(last["p"])
    assert integrity(client, upload(client))["tests"] == []
    assert client.get("/runs/" + a["id"]).json() == a
    history = client.get(f"/sessions/{ds['session_id']}/history").json()
    assert len(history) == 5 and history[1] == a
    for right, ok in [(b, True), (p, False)]:
        rows = client.get("/compare", params={"a": a["id"], "b": right["id"]}).json()[
            "metrics"
        ]
        assert rows and all(
            row["comparable"] == ok and ("absolute_difference" in row) == ok
            for row in rows
        )


@pytest.mark.parametrize(
    "change",
    [
        {"confirmed": False},
        {"sampling": "paired"},
        {"sampling": "repeated"},
        {"sampling": "unknown"},
    ],
)
def test_design(client, change):
    ds = upload(client)
    r = post(client, body(ds, **change))
    assert r["status"] == "blocked" and "test" not in r
    assert all(
        change.get("sampling", "independent") in METHODS[a["method"]].compatible_designs
        for a in r["alternatives"]
    )
    assert not integrity(client, ds)["tests"]


def test_validation(client):
    ds = upload(client)
    for params in ({"confidence_level": 1}, {"code": "print(123)"}, {"group_a": "B"}):
        assert (
            client.post("/runs", json=body(ds) | {"params": params}).status_code == 422
        )
    assert client.get("/runs/unknown").status_code == 404
    assert client.post("/datasets", files={"file": ("empty", b"")}).status_code == 422
    r = post(client, body(ds))
    r["views"][0]["data_ref"] = "bad"
    with pytest.raises(ValueError):
        Result.model_validate_json(json.dumps(r))


def test_immutable(client):
    r = post(client, body(upload(client)))
    with client.app.state.store.connect() as db:
        for sql in ["UPDATE runs SET result='{}'", "DELETE FROM runs"]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(sql)
    assert client.get("/runs/" + r["id"]).json() == r


def test_degenerate(client):
    ds = upload(client, b"value,y\n2,2\n2,4\n2,8\n")
    assert post(client, body(ds, "pearson"))["status"] == "blocked"
    single = upload(client, b"value\n5\n")
    sd = post(client, body(single, "describe"))["stats"][2]
    assert sd["value"] is None and sd["note"]


def test_reopen_and_changed_data(client):
    ds = upload(client)
    original = post(client, body(ds))
    assert original["effect"]["name"].startswith("Hedges")
    reverse = post(
        client,
        {"params": {"group_a": "B", "group_b": "A"}},
        "/runs/" + original["id"] + "/rerun",
    )
    assert reverse["stats"][0]["value"] == -3
    assert integrity(client, ds)["session_test_count"] == 1
    modified = upload(
        client, CSV.replace(b"A,10", b"A,11"), session_id=ds["session_id"]
    )
    post(client, body(modified))
    with TestClient(create_app(client.app.state.store.path)) as reopened:
        assert integrity(reopened, ds)["session_test_count"] == 2
        assert reopened.get("/runs/" + original["id"]).json() == original
        with reopened.app.state.store.connect() as db:
            assert db.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 2


def test_duplicate_units(client):
    ds = upload(client)
    r = post(client, body(ds, unit_id="group"))
    assert r["status"] == "blocked" and not integrity(client, ds)["tests"]
