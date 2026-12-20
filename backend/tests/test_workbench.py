"""The statistics bench computes only from real rows and refuses misleading comparisons."""
import json

import pytest

from brain import workbench as w
from dig import tools


def data(title, values, role="main", url=None):
    return {"title": title, "url": url or f"https://x.org/{title}", "columns": ["place", "year", title], "role": role, "provider": "World Bank",
            "rows": [[f"P{i}", "2020", str(v)] for i, v in enumerate(values)]}


def spec(i, name, unit="", **kw):
    return {"id": name, "table": i, "value_column": 2, "place_column": 0, "time_column": 1, "label": name, "unit": unit, "when": "", **kw}


@pytest.fixture
def plan(monkeypatch):
    from dig import llm
    box = {}
    monkeypatch.setattr(llm, "ask", lambda *a, **k: box["plan"])
    return box


def test_relationship_is_computed_and_mirror_is_not_suggested(plan):
    plan["plan"] = {"measures": [spec(0, "A"), spec(1, "B")], "view": "relationship", "x": "A", "y": "B"}
    out = w.build("claim", None, {"datasets": [data("a", range(30)), data("b", [i * 2 + i % 3 for i in range(30)])]})
    assert out["main"]["name"] == "correlation" and "r = +1.00" in out["main"]["line"]
    chart = out["main"]["chart"]           # bars are the easy read; the dots stay one tap away
    assert chart["kind"] == "bars" and [b["label"].split(" (")[0] for b in chart["bars"]] == ["Lowest", "Middle", "Highest"]
    assert "scatter" in [o["kind"] for o in chart["alternatives"]] and len(out["main"]["data"]["rows"]) == 30
    assert all(o["name"] != "correlation" for o in out["explore"])
    json.dumps(out, allow_nan=False)


def test_parts_of_one_chart_are_not_a_correlation_suggestion(plan):
    plan["plan"] = {"measures": [spec(0, "A"), spec(1, "B"), spec(2, "C")], "view": "relationship", "x": "A", "y": "B"}
    same = "https://x.org/survey"
    out = w.build("claim", None, {"datasets": [data("a", range(30), url=same), data("b", [i + 9 * (i % 3) for i in range(30)]),
                                               data("c", [30 - i for i in range(30)], url=same)]})
    pairs = [o["label"] for o in out["explore"] if o["name"] == "correlation"]
    assert pairs == ["B vs C"]


def test_too_few_places_is_no_correlation(plan):
    plan["plan"] = {"measures": [spec(0, "A"), spec(1, "B")], "view": "relationship", "x": "A", "y": "B"}
    assert w.build("claim", None, {"datasets": [data("a", range(6)), data("b", range(6))]}) is None


def test_gap_counts_both_directions(plan):
    plan["plan"] = {"measures": [spec(0, "A", "%"), spec(1, "B", "%")], "view": "gap", "x": "A", "y": "B"}
    pile = {"datasets": [data("a %", [5, 6, 7, 1]), data("b %", [1, 2, 3, 4])]}
    assert "higher than B in 3 of 4 places (2020)" in w.build("claim", None, pile)["main"]["line"]


def test_bad_columns_and_unstated_year_are_refused():
    t = [{"caption": "", **data("a", range(5))}]
    assert w._measure(spec(0, "A", value_column=9), t) is None
    assert w._measure(spec(0, "A", value_column=0), t) is None
    assert w._measure(spec(4, "A"), t) is None
    assert w._measure(spec(0, "A", time_column=None, when="1999"), t).when is None


def test_quoted_figures_need_the_number_in_the_quote_and_one_page(plan):
    rec = [{"supporting_passage": f"{who} drew {v} million viewers", "source_url": u, "relevance": "high"}
           for who, v, u in (("Men", "19.5", "p1"), ("Women", "7.8", "p1"), ("Other", "9.1", "p2"))]
    ev = [{"finding": 0, "thing": "Men", "value": "19.5 million"}, {"finding": 1, "thing": "Women", "value": "7.8 million"},
          {"finding": 2, "thing": "Other", "value": "9.1 million"}, {"finding": 1, "thing": "Made up", "value": "99 million"}]
    plan["plan"] = {"measures": [], "view": "none", "evidence": ev, "evidence_label": "Viewers"}
    out = w.build("claim", None, {"records": rec})
    assert [r[0] for r in out["main"]["data"]["rows"]] == ["Men", "Women"] and not out["main"]["measured"]
    plan["plan"]["evidence"] = [ev[0], ev[3]]
    assert w.build("claim", None, {"records": rec}) is None


def test_one_key_per_page_and_markdown_tables():
    assert tools.page_key("http://www.A.org/x/?utm_source=q") == tools.page_key("https://a.org/x")
    assert tools.page_key("https://a.org/x?id=1") != tools.page_key("https://a.org/x?id=2")
    t = tools.markdown_tables("text\n| Year | Value |\n|---|---|\n| 2020 | 1 |\n| 2021 | 2 |\n\nend")
    assert t == [{"caption": "", "columns": ["Year", "Value"], "rows": [["2020", "1"], ["2021", "2"]]}]


def test_a_table_that_already_holds_the_difference(plan):
    plan["plan"] = {"measures": [spec(0, "Female minus male years", "years")], "view": "gap", "x": "A", "y": None}
    plan["plan"]["measures"][0]["id"] = "A"
    pile = {"datasets": [data("difference in years", [5, 4, -1, 0])]}
    assert "above zero in 2 of 4 places (2020) and below zero in 1" in w.build("claim", None, pile)["main"]["line"]
    plan["plan"]["measures"][0]["label"] = "Income"
    assert w.build("claim", None, {"datasets": [data("income", [5, 4, -1, 0])]}) is None


def test_suggestions_skip_mirrors_and_size_effects(plan):
    plan["plan"] = {"measures": [spec(0, "Female years", "years"), spec(1, "Male years", "years")], "view": "gap", "x": "B", "y": "A"}
    plan["plan"]["measures"][0]["id"], plan["plan"]["measures"][1]["id"] = "A", "B"
    out = w.build("claim", None, {"datasets": [data("f years", [70 + i % 9 for i in range(30)]), data("m years", [66 + i % 8 for i in range(30)])]})
    assert out["main"]["name"] == "gap" and all(o["name"] != "gap" for o in out["explore"])
    big = [1.5 ** i for i in range(30)]
    plan["plan"] = {"measures": [spec(0, "A"), spec(1, "B")], "view": "compare", "x": "A", "y": None}
    out = w.build("claim", None, {"datasets": [data("people", big), data("cars", [b * 2 + i for i, b in enumerate(big)])]})
    assert all(o["name"] != "correlation" for o in out["explore"])


def test_gap_over_many_places_leads_with_bars_and_offers_a_pie(plan):
    plan["plan"] = {"measures": [spec(0, "A"), spec(1, "B")], "view": "gap", "x": "A", "y": "B"}
    pile = {"datasets": [data("a", [i + 2 if i % 5 else i - 1 for i in range(60)]), data("b", range(60))]}
    chart = w.build("claim", None, pile)["main"]["chart"]
    assert chart["kind"] == "bars" and len(chart["bars"]) == 2
    pie = next(o for o in chart["alternatives"] if o["kind"] == "donut")
    assert [s["display"] for s in pie["slices"]] == ["48 (80%)", "12 (20%)"]
    chart = w.build("In most countries A beats B", None, pile)["main"]["chart"]
    assert chart["kind"] == "donut" and chart["value"] == "48 of 60" and chart["alternatives"][0]["kind"] == "bars"
    assert w._pie([("only", 5), ("none", 0)], "places") is None


def test_tied_readings_are_not_split_into_made_up_groups():
    from brain import recommend
    tied = {"x": "X", "y": "Y", "points": [{"label": str(i), "x": 1 if i < 25 else i, "y": i} for i in range(30)]}
    assert recommend.grouped(tied) is None


def test_a_how_many_question_leads_with_the_split_not_the_ranking(plan):
    plan["plan"] = {"measures": [spec(0, "Balance", "%")], "view": "compare", "x": "A", "y": None}
    plan["plan"]["measures"][0]["id"] = "A"
    pile = {"datasets": [data("balance", [i - 30.5 for i in range(40)])]}
    main = w.build("Most countries run a deficit", None, pile)["main"]
    assert main["chart"]["kind"] == "donut" and main["chart"]["value"] == "31 of 40"
    assert main["line"].startswith("Balance is below zero in 31 of 40 places") and main["chart"]["alternatives"][0]["kind"] == "bars"
    plan["plan"]["view"] = "gap"           # one measure that is already a balance still gets its split
    assert w.build("Most countries run a deficit", None, pile)["main"]["chart"]["kind"] == "donut"
    plan["plan"]["view"] = "compare"
    main = w.build("Which country has the highest balance", None, pile)["main"]
    assert main["chart"]["kind"] != "donut" and main["line"].startswith("P39 has the highest")
