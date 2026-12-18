"""Offline checks for chart provenance, ordering, units and paired statistics."""

from types import SimpleNamespace

import pandas as pd
import pytest

from brain import charts
from brain.decision import Decision, calculate


def test_scatter_has_only_complete_rows_and_computed_fit():
    data = pd.DataFrame(
        {
            "id": ["a", "b", "c", "d", "e"],
            "x": [1, 2, None, 3, 4],
            "y": [8, 6, 7, 4, float("inf")],
        }
    )
    result = charts.statistics(data, ["x", "y"], ["First", "Second"], "id", "All")
    chart = result["chart"]
    assert chart["value"] == "-1.000"
    assert chart["fit"] == [[1, 8], [3, 4]]
    assert [p["label"] for p in chart["points"]] == ["a", "b", "d"]
    assert chart["table"]["rows"] == [["a", 1, 8], ["b", 2, 6], ["d", 3, 4]]
    assert chart["details"][-1]["value"] == "2"


@pytest.mark.parametrize("x", [[2, 2, 2], [1, None, 3]])
def test_unusable_pairs_do_not_draw(x):
    with pytest.raises(ValueError):
        charts.statistics(
            pd.DataFrame({"id": list("abc"), "x": x, "y": [1, 2, 3]}),
            ["x", "y"],
            ["X", "Y"],
            "id",
            "test",
        )


def test_histogram_accounts_for_each_value():
    df = pd.DataFrame({"key": list("abcdef"), "v": [0, 2, 4, 6, 8, None]})
    chart = charts.statistics(df, ["v"], ["Units"], "key", "test")["chart"]
    assert sum(b["count"] for b in chart["bins"]) == 5
    assert sum(b["highlight"] for b in chart["bins"]) == 1
    assert chart["value"] == "4"


def test_negative_bars_and_leading_ties():
    frame = pd.DataFrame({"name": list("abcd"), "v": [-2, -2, 0, 6]})
    results = charts.bars(frame, "name", "v")
    assert [b["highlight"] for b in results] == [True, True, False, False]
    assert results[0]["zero"] == 25 and results[0]["start"] == 0
    assert results[-1]["start"] == 25 and results[-1]["width"] == 75


def test_series_orders_by_observation_not_insertion():
    df = pd.DataFrame(
        {"date": ["2024-01-05", "2024-01-03", "2024-01-04"], "v": [3, 6, 2]}
    )
    chart = charts.series(df, "v", "units")["chart"]
    assert chart["value"] == "-3"
    assert [p["y"] for p in chart["view"]["points"]] == [6, 2, 3]


def test_calculation_trace_uses_real_results():
    d = Decision(
        path="compute",
        steps=[{"op": "multiply", "label": "Total", "a": "8", "b": "9"}],
        answer="{s1}",
    )
    _, table = calculate(d, "8 and 9")
    chart = charts.calculation(d, table)
    assert chart["value"] == "72" and chart["steps"] == [
        {"name": "Total", "value": "72"}
    ]


def test_join_pairs_on_year_and_identity(monkeypatch):
    a, b = "SP.DYN.LE00.IN", "SP.POP.TOTL"
    monkeypatch.setattr(
        charts,
        "structured",
        lambda *args: charts.Selection(
            entry_id="world-bank", columns=[a, b], params={"year": 2022}
        ),
    )

    def fetch(_, params, http):
        first = params["indicator"] == a
        rows = (
            [
                ["A", "AAA", 2022, 1],
                ["B", "BBB", 2022, 2],
                ["C", "CCC", 2022, 3],
                ["D", "DDD", 2022, 4],
            ]
            if first
            else [["C", "CCC", 2022, 6], ["B", "BBB", 2022, 4], ["A", "AAA", 2022, 2]]
        )
        return SimpleNamespace(
            columns=["country", "iso3", "year", "value"],
            rows=rows,
            meta={"url": "https://example.org"},
        )

    monkeypatch.setattr(charts, "fetch_entry", fetch)
    item = SimpleNamespace(
        comparison="relationship",
        time=SimpleNamespace(model_dump=lambda **kw: {}, end=None, default_used=False),
    )
    result = charts.analyse("Relationship", item, None, None)
    assert result["chart"]["value"] == "+1.000"
    assert len(result["chart"]["points"]) == 3
    assert len(result["references"]) == 1


def test_unused_steps_never_reach_chart_or_evidence():
    plan = Decision(
        path="compute",
        steps=[
            {"op": "multiply", "label": "Distractor", "a": "10", "b": "50"},
            {"op": "divide", "label": "Ratio", "a": "10", "b": "50"},
            {"op": "multiply", "label": "Percent", "a": "s2", "b": "100"},
        ],
        answer="{s3}%",
    )
    _, table = calculate(plan, "10 out of 50")
    chart = charts.calculation(plan, table)
    assert [r[0] for r in chart["table"]["rows"]] == ["s2", "s3"]
    assert chart["value"] == "20"


def test_world_bank_comparison_uses_scoped_values():
    frame = pd.DataFrame(
        {
            "country": ["East", "West"],
            "indicator": ["growth", "growth"],
            "year": [2024, 2024],
            "value": [30, 20],
        }
    )
    fact = {
        "kind": "versus",
        "column": "value",
        "value": 30,
        "rows": [row for _, row in frame.iterrows()],
    }
    result = charts.decorate(fact, {}, SimpleNamespace(unit="%", measure="growth"))
    assert "2024" in result["line"]
    assert result["chart"]["value"] == "10"
    assert result["chart"]["view"]["entities"] == ["East", "West"]
