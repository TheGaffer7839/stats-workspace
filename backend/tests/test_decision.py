import json
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import create_app
from brain.decision import Decision, calculate
from brain.research import Search, combine, scoped


def plan(**kwargs):
    return Decision.model_validate_json(json.dumps({"path": "compute", **kwargs}))


def test_direct_does_not_search(tmp_path):
    replies = iter(
        [
            {
                "path": "compute",
                "steps": [{"label": "Total", "op": "multiply", "a": "27", "b": "9"}],
                "answer": "Cost: {s1}",
            },
            {
                "path": "fact",
                "answer": "A counting unit.",
                "reference": "Measurement handbook",
            },
        ]
    )

    class Model:
        def complete(self, messages, max_tokens=None):
            assert messages[0]["content"].startswith("Decide what")
            return json.dumps(next(replies))

    def offline(url):
        raise AssertionError("unexpected search")

    client = TestClient(
        create_app(tmp_path / "first.db", llm_client=Model(), http_client=offline)
    )
    for q, expected in [("27 times 9", "243"), ("Explain this unit", "counting")]:
        data = client.post(
            "/brain/interpret", json={"answer_first": True, "question": q}
        ).json()
        assert expected in data["answer"]["line"]
        assert data["answer"]["offers"] and data["answer"]["source"]


def test_crossover_tie_and_discount():
    d = plan(
        crossover={
            "options": [
                {"name": "A", "fixed_fee": "48", "per_use": "4"},
                {"name": "B", "fixed_fee": "0", "per_use": "10"},
            ],
            "unit": "uses",
        }
    )
    line, table = calculate(d, "48 4 10")
    assert "9 uses" in line
    assert table["rows"] == [["8", "80", "80"], ["9", "84", "90"]]
    d = plan(
        steps=[
            {"label": "First", "op": "decrease_percent", "a": "50", "b": "20"},
            {"label": "Then", "op": "increase_percent", "a": "s1", "b": "5"},
        ],
        answer="${s2}",
    )
    assert calculate(d, "50 20 5")[0] == "$42.00"


@pytest.mark.parametrize("token", ["s2", "987654", "1+1", "__import__('sys')"])
def test_unverified_operand(token):
    d = plan(steps=[{"label": "Sum", "op": "add", "a": token, "b": "1"}], answer="{s1}")
    with pytest.raises(ValueError):
        calculate(d, "3 and 1")


def test_components_cannot_cross_periods():
    d = plan(
        path="external",
        parts=["first", "second"],
        steps=[{"label": "Total", "op": "multiply", "a": "p1", "b": "p2"}],
        answer="{s1}",
    )
    parts = [
        {"value": i, "label": "Part", "period": "2019", "source": {"name": "fixture"}}
        for i in (7, 8)
    ]
    assert "56" in combine(d, "total", parts)["line"]
    parts[1]["period"] = "2023"
    assert combine(d, "total", parts) is None


def test_unknown_entity_is_not_a_leader():
    df = pd.DataFrame({"country": ["East", "West"], "iso3": ["EAS", "WES"]})
    item = SimpleNamespace(entities=[], comparison="lookup")
    assert scoped(df, "North", item).empty
    assert scoped(df, "West", item).country.tolist() == ["West"]


def test_search_tries_independent_queries():
    class Provider:
        monid = None

        def search(self, q, **kw):
            if q == "first":
                raise OSError()
            return {"sources": [{"url": q}], "receipt": q}

    item = SimpleNamespace(
        entities=[],
        measure="value",
        time=SimpleNamespace(chosen="period"),
        topic="alternative",
    )
    out = Search(Provider(), item).search("first")
    assert {r["url"] for r in out["sources"]} == {"value period", "alternative"}


def test_spelled_quantity_is_grounded():
    d = plan(
        steps=[{"label": "Portion", "op": "divide", "a": "39", "b": "3"}], answer="{s1}"
    )
    assert calculate(d, "Three equal parts of 39")[0] == "13"
    with pytest.raises(ValueError):
        calculate(d, "Equal parts of 39")
