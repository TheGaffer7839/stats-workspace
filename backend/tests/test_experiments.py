import math

import pytest
from fastapi.testclient import TestClient

from api import create_app
from registry import METHODS
from registry.resampling import BOOTSTRAP, PERMUTATION

CSV = b"group,value,x,y,pre,post\nA,1,1,2,2,4\nA,2,2,3,4,8\nA,3,3,5,5,3\nA,4,4,4,7,7\nB,5,5,8,6,9\nB,6,6,7,5,6\nB,7,7,6,3,4\nB,100,8,9,9,12\nB,,9,11,7,8\n"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db")) as c:
        yield c


def create(c, method="welch_t", csv=CSV):
    ds = c.post("/datasets", files={"file": ("test.csv", csv)}).json()
    spec = METHODS[method]
    params = {}
    if method in {"one_sample_t", "z_test"}:
        params["mu_0"] = 1
    if method == "z_test":
        params["sigma"] = 2
    result = c.post(
        "/runs",
        json={
            "dataset_id": ds["dataset_id"],
            "method": method,
            "question": "Explore",
            "params": params,
            "design": {
                "sampling": "paired"
                if "paired" in spec.compatible_designs and method != "describe"
                else "independent",
                "confirmed": True,
                "variables": [{"name": r, "role": r} for r in spec.required_roles],
            },
        },
    )
    assert result.status_code == 200, result.text
    return result.json()


def rerun(c, r, processing, code=200):
    res = c.post(
        f"/runs/{r['id']}/rerun", json={"params": {"preprocessing": processing}}
    )
    assert res.status_code == code, res.text
    return res.json()


@pytest.mark.parametrize(
    ("op", "value", "n"),
    [
        ("==", 4, 1),
        ("!=", 4, 7),
        ("<", 4, 3),
        ("<=", 4, 4),
        (">", 4, 4),
        (">=", 4, 5),
        ("in", [1, 3, 4], 3),
    ],
)
def test_filter(client, op, value, n):
    r = create(client, "describe")
    out = rerun(client, r, {"filters": [{"column": "value", "op": op, "value": value}]})
    issues = out["data_issues"]
    assert (issues["n_input"], issues["n_used"], issues["n_dropped"]) == (9, n, 9 - n)
    assert issues["steps"][0]["n_dropped"] == 9 - n
    assert "filters.0" in out["provenance"]["preprocessing"][0]


@pytest.mark.parametrize(
    ("method", "threshold"), [("iqr", 1.5), ("zscore", 2), ("modified_z", 3.5)]
)
def test_outliers(client, method, threshold):
    r = create(client)
    out = rerun(
        client,
        r,
        {
            "outliers": {
                "method": method,
                "threshold": threshold,
                "columns": ["value", "x"],
            }
        },
    )
    issues = out["data_issues"]
    assert issues["n_used"] == 7
    assert [s["n_dropped"] for s in issues["steps"]] == [1, 1]
    assert out["stats"][0]["value"] == pytest.approx(-3.5)
    assert method in out["provenance"]["preprocessing"][0]


@pytest.mark.parametrize("fn", ["log", "log1p", "sqrt", "standardize"])
def test_transform(client, fn):
    r = create(client, "describe")
    out = rerun(client, r, {"transforms": [{"column": "value", "fn": fn}]})
    rows = out["data"]["observations"]["values_or_artifact_ref"]
    if fn == "standardize":
        assert sum(x["value"] for x in rows) == pytest.approx(0)
        assert sum(x["value"] ** 2 for x in rows) == pytest.approx(len(rows))
    else:
        assert rows[-1]["value"] == pytest.approx(getattr(math, fn)(100))
    assert out["data_issues"]["steps"][-1]["n_dropped"] == 0
    assert client.get("/runs/" + r["id"]).json() == r
    assert rerun(client, out, {})["stats"] == r["stats"]


@pytest.mark.parametrize(
    ("fn", "values"),
    [("log", "0\n2"), ("log1p", "-1\n2"), ("sqrt", "-2\n3"), ("standardize", "2\n2")],
)
def test_domain(client, fn, values):
    r = create(client, "describe", ("value\n" + values + "\n").encode())
    assert (
        fn
        in rerun(client, r, {"transforms": [{"column": "value", "fn": fn}]}, 422)[
            "detail"
        ]
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"filters": [{"column": "group", "op": "==", "value": "A"}]},
        {"filters": [{"column": "value", "op": "<=", "value": 5}]},
        {"filters": [{"column": "x", "op": "in", "value": 1}]},
        {"filters": [{"column": "unknown", "op": "==", "value": "A"}]},
        {"outliers": {"method": "iqr", "threshold": 0, "columns": ["x"]}},
        {"transforms": [{"column": "group", "fn": "log"}]},
        {"resampling": {"kind": "bootstrap", "seed": 42, "n_resamples": 199}},
        {"resampling": {"kind": "bootstrap", "seed": 42, "n_resamples": 10001}},
        {"code": "forbidden"},
    ],
)
def test_invalid(client, bad):
    r = create(client)
    assert rerun(client, r, bad, 422)["detail"]
    assert len(client.get(f"/sessions/{r['session_id']}/history").json()) == 1


@pytest.mark.parametrize(
    ("kind", "method"),
    [("bootstrap", m) for m in sorted(BOOTSTRAP)]
    + [("permutation", m) for m in sorted(PERMUTATION)],
)
def test_resampling(client, kind, method):
    r = create(
        client,
        method,
        b"group,successes,trials\nA,12,20\nB,10,25\n"
        if method == "proportions_z"
        else CSV,
    )
    opts = {"resampling": {"kind": kind, "seed": 42, "n_resamples": 300}}
    first = rerun(client, r, opts)
    extra = first["stats"][-1]
    assert extra == rerun(client, r, opts)["stats"][-1]
    assert first["test"] == r["test"]
    assert first["provenance"]["seed"] == 42 and extra["note"] == kind
    if kind == "permutation":
        assert 0 < extra["value"] <= 1
    else:
        assert extra["ci"]["lower"] <= extra["ci"]["upper"]
        assert extra["ci"]["level"] == 0.95
        if method in {
            "welch_t",
            "student_t",
            "pearson",
            "spearman",
            "kendall",
            "paired_t",
        }:
            assert extra["value"] == pytest.approx(r["stats"][0]["value"])


def test_sweeps(client):
    base = create(client)
    sid = "/sessions/" + base["session_id"]
    opts = {
        "filters": [{"column": "x", "op": "<=", "value": 7}],
        "outliers": {"method": "iqr", "columns": ["value"], "threshold": 1.5},
    }
    parent = rerun(client, base, opts)
    path = f"/runs/{parent['id']}"
    snapshot = client.get(sid + "/integrity").json()
    assert snapshot["session_test_count"] == 2 and snapshot["exploratory_count"] == 0
    ids = []
    for param, values in [
        ("confidence_level", [0.8, 0.99]),
        ("outliers.threshold", [1, 2]),
        ("filters.0.value", [7, 6, 3]),
    ]:
        res = client.post(path + "/sweep", json={"param": param, "values": values})
        assert res.status_code == 200, res.text
        sweep = res.json()
        ids.append(sweep["sweep_id"])
        assert sweep["exploratory"] and sweep["param"] == param
        points = sweep["points"]
        assert [p["value"] for p in points] == values
        assert points[0]["estimate"] == parent["stats"][0]["value"]
        assert points[0]["p"] == parent["test"]["p"]
        if param == "confidence_level":
            assert points[0]["ci_upper"] < points[1]["ci_upper"]
        if param.startswith("filters"):
            assert points[1]["n_used"] == 6
            assert points[-1]["status"] == "error" and points[-1]["error"]
            assert points[-1]["n_used"] == 3
    assert client.get(path).json() == parent
    child = client.post(
        path + "/rerun", json={"params": {"confidence_level": 0.9}}
    ).json()
    assert child["data_issues"] == parent["data_issues"]
    with TestClient(create_app(client.app.state.store.path)) as reopened:
        history = reopened.get(sid + "/history").json()
        assert len(history) == 6
        assert [x["sweep_id"] for x in history[2:5]] == ids
        assert history[-1] == child
        assert reopened.get(sid + "/integrity").json() == snapshot | {
            "exploratory_count": 3
        }
    for param, values in [
        ("confidence_level", [0.95] * 26),
        ("filters.1.value", [5]),
        ("bad", [1]),
        ("confidence_level", []),
    ]:
        assert (
            client.post(
                path + "/sweep", json={"param": param, "values": values}
            ).status_code
            == 422
        )


def test_support(client):
    items = {x["id"]: x["preprocessing_support"] for x in client.get("/methods").json()}
    assert set(items) == set(METHODS)
    assert items["welch_t"]["resampling"] == ["bootstrap", "permutation"]
    assert items["pearson"]["resampling"] == ["bootstrap"]
    assert items["describe"]["resampling"] == []
    assert rerun(
        client,
        create(client, "pearson"),
        {"resampling": {"kind": "permutation", "seed": 1, "n_resamples": 200}},
        422,
    )


def test_pipeline_order_and_history(client):
    r = create(client)
    opts = {
        "filters": [
            {"column": "group", "op": "in", "value": ["A", "B"]},
            {"column": "x", "op": "<=", "value": 8},
        ],
        "outliers": {"method": "iqr", "threshold": 1.5, "columns": ["value"]},
        "transforms": [{"fn": "log", "column": "value"}],
        "resampling": {"kind": "bootstrap", "n_resamples": 200, "seed": 21},
    }
    out = rerun(client, r, opts)
    issues = out["data_issues"]
    assert [s["n_dropped"] for s in issues["steps"]] == [0, 1, 1, 0, 0, 0]
    assert issues["n_used"] == 7 and issues["n_input"] == 9 and issues["n_dropped"] == 2
    assert [s["step"] for s in issues["steps"]] == out["provenance"]["preprocessing"]
    assert out["provenance"]["execution_params"]["preprocessing"] == opts
    assert out["stats"][1]["value"] == pytest.approx(math.log(24) / 4)
    assert client.get("/runs/" + out["id"]).json() == out
    assert client.get("/runs/" + r["id"]).json() == r


def test_changed_measurement_and_duplicate_sample(client):
    r = create(client)
    transformed = rerun(client, r, {"transforms": [{"column": "value", "fn": "log"}]})
    assert transformed["test"]["hypothesis_id"] != r["test"]["hypothesis_id"]
    same = rerun(client, r, {"filters": [{"column": "x", "op": "<=", "value": 8}]})
    assert same["test"]["hypothesis_id"] == r["test"]["hypothesis_id"]
    info = client.get("/sessions/" + r["session_id"] + "/integrity").json()
    assert info["session_test_count"] == 2
