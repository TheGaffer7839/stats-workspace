import json

import pytest
from fastapi.testclient import TestClient

from api import create_app
from registry import METHODS


class Fake:
    def __init__(self):
        self.calls = []
        self.responses = []

    def complete(self, messages):
        self.calls.append(messages)
        response = self.responses.pop(0)
        return response if isinstance(response, str) else json.dumps(response)


@pytest.fixture
def workspace(tmp_path):
    fake = Fake()
    with TestClient(create_app(tmp_path / "stats.db", llm_client=fake)) as client:
        ds = client.post(
            "/datasets",
            files={
                "file": (
                    "demo.csv",
                    b"group,score,x,flag\nA,1,2,1\nA,2,8,0\nA,4,3,1\nA,100,4,1\nB,3,6,0\nB,4,7,1\nB,5,9,1\nB,6,10,0\n",
                )
            },
        ).json()
        yield (
            client,
            fake,
            {
                "session_id": ds["session_id"],
                "dataset_id": ds["dataset_id"],
                "question": "Compare groups.",
            },
        )


def candidate(rank=1, **changes):
    return {
        "method": "welch_t",
        "rank": rank,
        "params": {},
        "column_roles": {"value": "score", "group": "group"},
        "why": "Compare means.",
    } | changes


def plan(*candidates):
    return {
        "plan_id": "ignored",
        "question": "ignored",
        "candidates": list(candidates),
        "interpretation": "Compare scores.",
        "proposed_design": {
            "sampling": "independent",
            "reasoning": "Different people.",
        },
        "clarifying_questions": [
            {"id": "q", "text": "Separate groups?", "options": ["yes", "no"]}
        ],
        "assumptions_to_state": [],
    }


def run(workspace, **changes):
    c, f, req = workspace
    f.responses.append(plan(candidate(**changes)))
    item = c.post("/plan", json=req).json()
    r = c.post("/plan/" + item["plan_id"] + "/confirm", json={"candidate_rank": 1})
    assert r.status_code == 200, r.text
    return r.json()


def draft(**fields):
    return {
        "tldr": "Scores differ.",
        "technical": "Compare the groups.",
        "caveats": [],
    } | fields


def test_catalogue(workspace):
    c, f, _ = workspace
    items = c.get("/methods").json()
    methods = {x["id"]: x for x in items}
    assert len(items) == len(methods) == len(METHODS)
    assert set(methods) == set(METHODS)
    assert all(
        x["description"]
        and set(x["required_roles"].values()) <= {"categorical", "numeric", "binary"}
        for x in items
    )
    assert methods["logistic"]["required_roles"]["y"] == "binary"
    assert methods["welch_t"]["params_schema"]["confidence_level"]["max"] == 0.999
    assert methods["z_test"]["params_schema"]["sigma"]["exclusive_min"]
    assert not f.calls


@pytest.mark.parametrize(
    "change",
    [
        {"method": "imaginary"},
        {"column_roles": {"value": "fake", "group": "group"}},
        {"column_roles": {"value": "group", "group": "score"}},
        {"method": "logistic", "column_roles": {"x": "x", "y": "score"}},
        {"method": "paired_t", "column_roles": {"pre": "x", "post": "score"}},
        {"params": {"confidence_level": 1.1}},
        {"params": {"code": "not a parameter"}},
        {
            "method": "z_test",
            "column_roles": {"value": "score"},
            "params": {"mu_0": 1, "sigma": 0},
        },
    ],
)
def test_filter(workspace, change):
    c, f, req = workspace
    f.responses.append(plan(candidate(**change), candidate(2)))
    item = c.post("/plan", json=req).json()
    assert item["candidates"] == [candidate(2)]
    assert item["question"] == req["question"] and item["plan_id"] != "ignored"
    sent = json.loads(f.calls[0][-1]["content"])
    assert sent["catalogue"] == c.get("/methods").json()
    assert sent["profile"]["samples"]["score"] == [1, 2, 4]


def test_reject(workspace):
    c, f, req = workspace
    assert c.post("/plan", json=req | {"session_id": "wrong"}).status_code == 404
    assert not f.calls
    f.responses.append(plan(candidate(method="imaginary")))
    r = c.post("/plan", json=req)
    assert r.status_code == 422 and "unknown method" in r.text


def test_reopen_confirm(workspace):
    c, f, req = workspace
    f.responses.extend(["invalid", plan(candidate())])
    item = c.post("/plan", json=req).json()
    assert "validation errors" in f.calls[1][-1]["content"]
    path = f"/plan/{item['plan_id']}/confirm"
    with TestClient(create_app(c.app.state.store.path, llm_client=f)) as reopened:
        assert (
            reopened.post(
                path, json={"candidate_rank": 1, "design": {"sampling": "paired"}}
            ).status_code
            == 422
        )
        result = reopened.post(
            path,
            json={
                "candidate_rank": 1,
                "design": {"unit": "person"},
                "answers": {"q": "yes"},
            },
        ).json()
        assert result["design"]["confirmed"] is True
        assert result["design"]["unit"] == "person"
        assert result["design"]["details"]["answers"] == {"q": "yes"}
        assert result == reopened.get("/runs/" + result["id"]).json()
        assert len(f.calls) == 2


def test_confirm_column_roles(workspace):
    c, f, req = workspace
    f.responses.append(
        plan(candidate(method="pearson", column_roles={"x": "x", "y": "score"}))
    )
    item = c.post("/plan", json=req).json()
    path = f"/plan/{item['plan_id']}/confirm"
    bad = c.post(
        path, json={"candidate_rank": 1, "column_roles": {"x": "group", "y": "score"}}
    )
    assert bad.status_code == 422 and "group must be numeric" in bad.text
    result = c.post(
        path, json={"candidate_rank": 1, "column_roles": {"x": "flag", "y": "score"}}
    ).json()
    assert {v["role"]: v["name"] for v in result["design"]["variables"]} == {
        "x": "flag",
        "y": "score",
    }


def test_schema_failure(workspace):
    c, f, req = workspace
    f.responses.extend([{}, {}])
    assert c.post("/plan", json=req).status_code == 502
    assert len(f.calls) == 2


def test_grounding_cache(workspace):
    c, f, _ = workspace
    r = run(workspace)
    path = "/runs/" + r["id"] + "/interpret"
    bad = draft(
        tldr="Scores differ. The mean was 987.654.",
        technical="The difference was 21.5.",
        caveats=["Uncertain. Fabricated 9.99e6."],
    )
    f.responses.extend([bad, bad])
    item = c.post(path).json()
    assert item["warning"] and item["tldr"] == "Scores differ."
    assert "987" not in str(item) and "9.99e6" not in str(item)
    assert "987.654" in json.loads(f.calls[-1][-1]["content"])["ungrounded_numbers"]
    assert "Bonferroni" in item["technical"] and "BH" in item["technical"]
    assert any("Normality" in s for s in item["caveats"])
    assert c.post(path).json() == item and len(f.calls) == 3
    run(workspace, method="pearson", column_roles={"x": "x", "y": "score"})
    f.responses.append(draft())
    assert not c.post(path).json()["warning"]
    assert len(f.calls) == 5
    payload = json.loads(f.calls[-1][-1]["content"])
    assert payload["integrity"]["session_test_count"] == 2 and payload["result"] == r


def test_descriptive_significance(workspace):
    c, f, _ = workspace
    r = run(workspace, method="describe", column_roles={"value": "score"})
    f.responses.extend([draft(tldr="Statistically significant. Scores vary.")] * 2)
    item = c.post("/runs/" + r["id"] + "/interpret").json()
    assert item["tldr"] == "Scores vary." and item["warning"]


def test_grounding_second_attempt(workspace):
    c, f, _ = workspace
    r = run(workspace)
    f.responses.extend(
        [
            draft(tldr="Invented 9999."),
            draft(technical=f"At 95% confidence, p = {r['test']['p']:.4f}."),
        ]
    )
    item = c.post("/runs/" + r["id"] + "/interpret").json()
    assert not item["warning"] and "95%" in item["technical"]


def test_smoke(monkeypatch, capsys):
    import sys

    from scripts import model_smoke

    fake = Fake()
    fake.responses.extend(
        [
            {"ok": True},
            plan(candidate(method="describe", column_roles={"value": "height"})),
        ]
    )
    monkeypatch.setattr(model_smoke, "Client", lambda: fake)
    monkeypatch.setattr(sys, "argv", ["model_smoke.py"])
    assert model_smoke.main() == 0
    assert capsys.readouterr().out.count("PASS") == 3


def test_transport(monkeypatch):
    from llm import client

    monkeypatch.setenv("LLM_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1/")

    def post(url, headers, json, timeout):
        assert url == "https://provider.example/v1/chat/completions"
        assert headers["Authorization"] == "Bearer fake"
        assert json["model"] == "test-model"
        assert json["response_format"] == {"type": "json_object"}
        return client.httpx2.Response(
            200,
            request=client.httpx2.Request("POST", url),
            json={"choices": [{"message": {"content": "{}"}}]},
        )

    monkeypatch.setattr(client.httpx2, "post", post)
    assert client.Client().complete([]) == "{}"
