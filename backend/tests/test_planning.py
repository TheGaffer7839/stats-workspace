import json

import pytest
from fastapi.testclient import TestClient

import pandas as pd

from api import create_app
from contract import Result
from llm.interpret import INTERPRET_MAX_TOKENS, Explanation, display, display_p
from llm.interpret import grounded_values, screen
from llm.planning import PLAN_MAX_TOKENS, compact_catalogue
from registry import METHODS


class Fake:
    def __init__(self):
        self.calls = []
        self.caps = []
        self.responses = []

    def complete(self, messages, max_tokens=None):
        self.calls.append(messages)
        self.caps.append(max_tokens)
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
    ids = [m["id"] for m in sent["catalogue"]]
    assert {"welch_t", "pearson", "logistic"} <= set(ids) <= set(METHODS)
    assert all("params_schema" not in m for m in sent["catalogue"])
    assert f.caps[0] == PLAN_MAX_TOKENS
    assert sent["profile"]["samples"]["score"] == [1, 2, 4]


def test_reject(workspace):
    c, f, req = workspace
    assert c.post("/plan", json=req | {"session_id": "wrong"}).status_code == 404
    assert not f.calls
    f.responses.extend([plan(candidate(method="imaginary"))] * 2)
    r = c.post("/plan", json=req)
    assert r.status_code == 422 and "unknown method" in r.text
    assert len(f.calls) == 2


def test_plan_retry_with_reasons(workspace):
    c, f, req = workspace
    f.responses.extend([plan(candidate(method="imaginary")), plan(candidate())])
    item = c.post("/plan", json=req).json()
    assert [x["method"] for x in item["candidates"]] == ["welch_t"]
    retry = json.loads(f.calls[1][-1]["content"])
    assert "unknown method" in retry["rejected"][0]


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


def test_compact_catalogue():
    numeric = pd.DataFrame({"a": [1.5, 2.5, 3.5], "b": [2.1, 3.2, 4.3]})
    items = {m["id"]: m for m in compact_catalogue(numeric)}
    assert "pearson" in items and "welch_t" not in items and "logistic" not in items
    assert items["z_test"]["required_params"].keys() == {"mu_0", "sigma"}
    assert all("optional_params" not in m for m in items.values())
    assert all(len(m["about"]) <= 110 for m in items.values())


def stat(result, name):
    return next(s["value"] for s in result["stats"] if s["name"] == name)


def test_interpret_rounded(workspace):
    c, f, _ = workspace
    r = run(workspace)
    f.responses.append(draft())
    c.post("/runs/" + r["id"] + "/interpret")
    assert f.caps[-1] == INTERPRET_MAX_TOKENS
    sent = json.loads(f.calls[-1][-1]["content"])["result"]
    floats = []

    def walk(x):
        if isinstance(x, float):
            floats.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(sent)
    assert floats and all(len(repr(x).split(".")[-1]) <= 4 for x in floats)
    assert sent["test"]["p"] == display_p(r["test"]["p"])


def test_interpret_accepts_rounded_rejects_invented(workspace):
    c, f, _ = workspace
    r = run(workspace)
    diff, p = stat(r, "mean_difference"), r["test"]["p"]
    good = (
        f"The difference was {display(diff)} with p = {display_p(p)}. "
        f"Group B scored {abs(display(diff))} points lower."
    )
    f.responses.append(draft(tldr=good))
    calls = len(f.calls)
    item = c.post("/runs/" + r["id"] + "/interpret").json()
    assert not item["warning"] and item["tldr"] == good and len(f.calls) == calls + 1
    invented = f"The difference was {abs(display(diff)) + 0.5}. Scores differ."
    # A second test changes the correction revision, so the cache refreshes.
    run(workspace, method="pearson", column_roles={"x": "x", "y": "score"})
    f.responses.extend([draft(tldr=invented)] * 2)
    item = c.post("/runs/" + r["id"] + "/interpret").json()
    assert item["warning"] and item["tldr"] == "Scores differ."


def test_retry_failure_keeps_screened_draft(workspace):
    c, f, _ = workspace
    r = run(workspace)
    f.responses.extend(
        [draft(tldr="Scores differ. Invented 9999."), "not json", "not json"]
    )
    item = c.post("/runs/" + r["id"] + "/interpret").json()
    assert item["warning"] and item["tldr"] == "Scores differ."


def test_p_floor_bound(workspace):
    r = Result.model_validate_json(json.dumps(run(workspace)))
    text = Explanation(tldr="Means differ (p < 0.001).", technical="t.", caveats=[])
    for p, ok in [(0.0002, True), (0.02, False)]:
        res = r.model_copy(update={"test": r.test.model_copy(update={"p": p})})
        values = grounded_values(res, {}, {})
        tldr, _, _, bad, _ = screen(text, res, values)
        assert (tldr == text.tldr and not bad) if ok else (bad == ["0.001"])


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
    payload = json.loads(f.calls[-1][-1]["content"])["result"]
    assert payload["tests_in_session"] == 2 and payload["method"] == r["method"]
    assert "observations" not in json.dumps(payload)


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


def test_reasoning_switch_and_cap(monkeypatch):
    from llm import client

    monkeypatch.setenv("LLM_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    sent = []

    def post(url, headers, json, timeout):
        sent.append(json)
        return client.httpx2.Response(
            200,
            request=client.httpx2.Request("POST", url),
            json={
                "choices": [
                    {"finish_reason": post.finish, "message": {"content": "{}"}}
                ]
            },
        )

    post.finish = "stop"
    monkeypatch.setattr(client, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(client.httpx2, "post", post)
    monkeypatch.delenv("LLM_DISABLE_THINKING", raising=False)
    client.Client().complete([], 500)
    assert "reasoning_effort" not in sent[-1] and "max_tokens" not in sent[-1]
    monkeypatch.setenv("LLM_DISABLE_THINKING", "1")
    assert client.Client().complete([], 500) == "{}"
    assert sent[-1]["reasoning_effort"] == "none" and sent[-1]["max_tokens"] == 500
    post.finish = "length"
    with pytest.raises(client.ProviderError, match="length cap"):
        client.Client().complete([], 500)
