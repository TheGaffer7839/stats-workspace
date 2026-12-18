"""Recommendations depend on both the question and complete verified values."""

import pandas as pd
import pytest
from brain import charts, recommend


def pick(q):
    result = recommend.supplied(q)
    c = result["chart"]
    assert c["why"] and all(a["why"] for a in c["alternatives"])
    return c


def test_whole_uses_all_rows():
    c = pick("Show the mix? A 40%, B 20%, C 15%, D 10%, E 8%, F 4%, G 3%")
    assert c["kind"] == "donut"
    assert len(c["slices"]) == 6
    assert c["slices"][-1] == {
        "label": "Other",
        "value": 7,
        "display": "7%",
        "offset": 93,
    }
    assert len(c["table"]["rows"]) == 7
    assert len(c["alternatives"][0]["bars"]) == 7


@pytest.mark.parametrize(
    "data", ["A 60%, B 25%, C 30%", "A 85%, B 20%, C -5%", "A 2%, B 8%, C 10%"]
)
def test_not_a_whole(data):
    c = pick("What are the shares? " + data)
    assert c["kind"] == "bars"
    assert "donut" not in [a["kind"] for a in c["alternatives"]]


def test_question_matters():
    data = " Team,Wins; Red,60; Green,40"
    assert pick("Compare the teams?" + data)["kind"] == "pair"
    assert pick("Rank teams?" + data)["kind"] == "bars"
    assert pick("Show the mix?" + data)["kind"] == "bars"


def test_time_orders_dates_and_groups_only_complete_composition():
    data = " Year,X,Y,Z; 2025,20%,35%,45%; 2023,34%,21%,45%"
    c = pick("How did the mix change?" + data)
    assert c["kind"] == "stacked" and c["stacks"][0]["label"] == "2023"
    assert pick("Show the trends?" + data)["kind"] == "multiples"
    assert pick("Show the mix?" + data.replace("35%", "15%"))["kind"] == "multiples"
    c = pick("Trend? Month,Cost; Mar,100; Feb,10; Jan,20")
    assert c["kind"] == "line" and c["value"] == "+80"
    assert c["view"]["points"][0]["t"] == "Jan"


def test_spread_or_fit():
    c = pick("What is the spread? Batch,Days; B,23; C,18; D,64")
    assert c["kind"] == "histogram" and c["alternatives"][0]["kind"] == "box"
    c = pick("Are they related? Batch,Days,Cost; B,23,46; C,18,36; D,64,128")
    assert c["kind"] == "scatter" and c["value"] == "+1.000"


def test_map_coverage_and_ranking():
    codes = list(recommend.outlines())[:10]
    df = pd.DataFrame({"iso3": codes, "country": codes, "value": list(range(10))})
    geo = recommend.geography(df, "country", "value")
    assert sum("band" in p for p in geo["regions"]) == 10
    card = charts.card(
        "bars",
        "Income",
        "Highest",
        "9",
        [],
        table=charts.table(df[["country", "value"]]),
        geo=geo,
    )
    assert recommend.recommend(card, "Map income by country")["kind"] == "map"
    assert recommend.recommend(card, "Rank countries by income")["kind"] == "bars"
    df.loc[:3, "iso3"] = list("ABCD")
    assert recommend.geography(df, "country", "value") is None
    assert recommend.recommend(dict(card, geo=None), "Map income")["kind"] == "bars"


@pytest.mark.parametrize(
    "q",
    [
        "Show the mix? A 10%, B 20",
        "Trend? Year,A,B; 2023,5,6; 2023,4,3",
        "Rank? City,Sales; A,1; B,NaN",
    ],
)
def test_bad_rows_are_not_plotted(q):
    assert recommend.supplied(q) is None
