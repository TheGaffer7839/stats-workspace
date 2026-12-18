import json

import pandas as pd
import pytest
from statsmodels.stats.proportion import proportion_confint

from sources import (
    GRID_POINTS,
    SourceFetchError,
    build_grid,
    fetch_entry,
    fetch_football,
    fetch_fx,
    fetch_pageviews,
    fetch_weather,
    football_grid,
    get_entry,
    headline,
    list_entries,
    sufficiency,
    to_csv_bytes,
)
import sources
from sources.select import fast_path, suggest


def no_net(url):
    raise AssertionError(f"network call attempted in a test: {url}")


# ---------------------------------------------------------------------------
# Fetchers (canned HTTP)
# ---------------------------------------------------------------------------


def test_fx_parses_rates_and_orders_days():
    calls = []
    body = {"base": "EUR", "rates": {
        "2024-01-05": {"USD": 1.083}, "2024-01-04": {"USD": 1.08}, "2024-01-02": {"USD": 1.078},
    }}

    def http(url):
        calls.append(url)
        return (200, body)

    r = fetch_fx({"base": "eur", "quote": "usd", "start": "2024-01-01", "end": "2024-01-31"}, http)
    assert len(calls) == 1
    assert "from=EUR&to=USD" in calls[0]
    assert r.rows == [
        ["2024-01-02", 1.078, "2024"], ["2024-01-04", 1.08, "2024"], ["2024-01-05", 1.083, "2024"],
    ]
    assert r.units == {"rate": "USD per EUR"}
    assert r.provenance["publisher"] == "ECB reference rates, served by Frankfurter"


def test_fx_404_is_honest():
    with pytest.raises(SourceFetchError) as ei:
        fetch_fx({"base": "EUR", "quote": "ZZZ", "start": "2024-01-01", "end": "2024-01-31"},
                 lambda url: (404, {"error": "nope"}))
    assert ei.value.status == 404
    assert "ZZZ" in str(ei.value)


def test_fx_rejects_bad_params():
    bad = [
        {"base": "EU", "quote": "USD", "start": "2024-01-01", "end": "2024-01-31"},
        {"base": "EUR", "quote": "EUR", "start": "2024-01-01", "end": "2024-01-31"},
        {"base": "EUR", "quote": "USD", "start": "2024-01-31", "end": "2024-01-01"},
    ]
    for params in bad:
        with pytest.raises(ValueError):
            fetch_entry("fx-frankfurter", params, no_net)


def test_fx_four_year_cap():
    with pytest.raises(ValueError, match="cap"):
        fetch_entry("fx-frankfurter",
                    {"base": "EUR", "quote": "USD", "start": "2018-01-01", "end": "2024-01-01"},
                    no_net)


def test_weather_geocodes_place_then_fetches():
    calls = []

    def http(url):
        calls.append(url)
        if "geocoding-api" in url:
            return (200, {"results": [{"name": "London", "country_code": "GB",
                                       "admin1": "England", "latitude": 51.5074,
                                       "longitude": -0.1278}]})
        return (200, {"daily": {
            "time": ["2024-06-01", "2024-06-02"],
            "temperature_2m_mean": [18.1, 19.2],
            "temperature_2m_max": [22.0, 23.5],
            "temperature_2m_min": [12.4, 13.1],
            "precipitation_sum": [0.0, 2.5],
        }})

    r = fetch_weather({"place": "London", "start": "2024-06-01", "end": "2024-06-02"}, http)
    assert len(calls) == 2
    assert "name=London" in calls[0]
    assert "latitude=51.5074" in calls[1]
    assert r.rows[0] == ["2024-06-01", 18.1, 22.0, 12.4, 0.0, "2024-06"]
    assert r.units["precipitation_sum"] == "millimeters"
    assert r.meta["location"]["name"] == "London"


def test_weather_requires_place_or_coordinates():
    with pytest.raises(ValueError, match="place"):
        fetch_weather({"start": "2024-06-01", "end": "2024-06-02"}, no_net)
    with pytest.raises(ValueError, match="both"):
        fetch_weather({"place": "London", "latitude": 51.5,
                       "start": "2024-06-01", "end": "2024-06-02"}, no_net)


def test_weather_unknown_place_is_404():
    def http(url):
        if "geocoding-api" in url:
            return (200, {"results": []})
        raise AssertionError(f"network call attempted in a test: {url}")

    with pytest.raises(SourceFetchError) as ei:
        fetch_weather({"place": "Atlantis", "start": "2024-06-01", "end": "2024-06-02"}, http)
    assert ei.value.status == 404
    assert "Atlantis" in str(ei.value)


def test_pageviews_parses_months():
    http = lambda url: (200, {"items": [
        {"timestamp": "2024010100", "views": 100},
        {"timestamp": "2024020100", "views": 120},
    ]})
    r = fetch_pageviews({"article": "Artificial Intelligence", "start": "2024-01", "end": "2024-02"}, http)
    assert r.rows == [["2024-01", 100, "2024"], ["2024-02", 120, "2024"]]
    assert r.columns == ["month", "views", "year"]


def test_pageviews_caps_at_sixty_months():
    with pytest.raises(ValueError, match="60-month"):
        fetch_entry("wikipedia-pageviews",
                    {"article": "Artificial intelligence", "start": "2000-01", "end": "2006-06"},
                    no_net)


def test_pageviews_rejects_future_months():
    with pytest.raises(ValueError, match="future"):
        fetch_entry("wikipedia-pageviews",
                    {"article": "Artificial intelligence", "start": "2027-01", "end": "2027-03"},
                    no_net)


def test_pageviews_404_names_the_page():
    with pytest.raises(SourceFetchError) as ei:
        fetch_entry("wikipedia-pageviews",
                    {"article": "Not A Real Page", "start": "2024-01", "end": "2024-02"},
                    lambda url: (404, {"type": "about:blank"}))
    assert ei.value.status == 404
    assert "Not A Real Page" in str(ei.value)


def test_football_is_pinned_and_offline():
    r = fetch_entry("football-pl-2015-16", {}, no_net)
    assert r.columns == ["match_id", "team", "opponent_tier", "share", "won"]
    df = pd.DataFrame(r.rows, columns=r.columns)
    assert len(df) == 760
    assert set(df["opponent_tier"].unique()) == {"Top 6", "Middle 8", "Bottom 6"}
    assert (df["share"] > 0).all() and (df["share"] < 100).all()
    assert set(df["won"].unique()) == {0, 1}
    assert r.provenance["snapshot"].startswith("pinned upstream commit 4b73468")


def test_football_rejects_parameters():
    with pytest.raises(ValueError, match="no parameters"):
        fetch_entry("football-pl-2015-16", {"season": "2019"}, no_net)


# ---------------------------------------------------------------------------
# Entry listing
# ---------------------------------------------------------------------------


def test_list_entries_is_stable_public_shape():
    entries = {e["id"]: e for e in list_entries()}
    assert set(entries) == {e.id for e in sources.EXTRA} | {"fx-frankfurter", "fx-ranking", "weather-open-meteo",
                            "wikipedia-pageviews", "football-pl-2015-16"}
    for entry in entries.values():
        assert entry["schema"]
        assert entry["provenance"]["publisher"]
        assert entry["sufficiency"]["min_rows"] >= 1
        assert entry["primary"]["numeric"] in {s["name"] for s in entry["schema"]}
        for spec in entry["schema"]:
            assert spec["kind"] in ("category", "quantity")
    fx = entries["fx-frankfurter"]["params"]
    assert [p["default"] for p in fx if p["name"] in ("base", "quote")] == ["EUR", "USD"]
    assert entries["football-pl-2015-16"]["params"] == []
    json.dumps(entries)  # JSON-safe end to end


# ---------------------------------------------------------------------------
# Sufficiency: "missing exactly X"
# ---------------------------------------------------------------------------


def test_sufficiency_reports_exactly_what_is_missing():
    entry = get_entry("fx-frankfurter")
    df = pd.DataFrame({"rate": [1.0, 1.1]})
    s = sufficiency(entry, df)
    assert not s["ok"]
    assert s["n"] == 2
    assert s["required_rows"] == 5
    assert f"only 2 rows; {entry.sufficiency['note']}" in s["missing"]
    assert "column 'date' is absent" in s["missing"]
    assert "column 'year' is absent" in s["missing"]

    good = pd.DataFrame({
        "date": [f"2024-01-{i:02d}" for i in range(1, 8)],
        "rate": [1.0 + 0.01 * i for i in range(7)],
        "year": ["2024"] * 7,
    })
    assert sufficiency(entry, good)["ok"]


# ---------------------------------------------------------------------------
# The grid, on an exactly-computable 0..48 scale (49 integer points)
# ---------------------------------------------------------------------------


def _grid_df(won=None):
    data = {"x": list(range(49))}
    if won is not None:
        data["won"] = won
    return pd.DataFrame(data)


WINS_MID = [1 if 12 <= i <= 35 else 0 for i in range(49)]  # 24 of 49
WINS_LEFT = [1 if i < 25 else 0 for i in range(49)]


def test_grid_counts_and_shares_exact():
    g = build_grid(_grid_df(), "x", lo=0, hi=48)
    assert g["n"] == 49 and g["step"] == pytest.approx(1.0)
    assert len(g["points"]) == GRID_POINTS
    p24 = next(p for p in g["points"] if p["t"] == pytest.approx(24.0))
    assert p24["above"]["n"] == 25 and p24["below"]["n"] == 24
    assert p24["share_above"] == pytest.approx(25 / 49)
    p0 = g["points"][0]
    assert p0["above"]["n"] == 49 and p0["below"]["n"] == 0
    assert p0["share_below"] == pytest.approx(0.0)


def test_grid_outcome_rates_and_wilson():
    g = build_grid(_grid_df(WINS_MID), "x", outcome="won", lo=0, hi=48)
    p24 = next(p for p in g["points"] if p["t"] == pytest.approx(24.0))
    # x >= 24 -> wins at 24..35 (12); x < 24 -> wins at 12..23 (12).
    assert p24["above"]["n"] == 25 and p24["above"]["rate"] == pytest.approx(12 / 25)
    assert p24["below"]["n"] == 24 and p24["below"]["rate"] == pytest.approx(12 / 24)
    lo, hi = proportion_confint(12, 25, alpha=0.05, method="wilson")
    assert p24["above"]["ci"] == pytest.approx([lo, hi])
    lo, hi = proportion_confint(12, 24, alpha=0.05, method="wilson")
    assert p24["below"]["ci"] == pytest.approx([lo, hi])
    assert g["outcome"] == "won"


def test_grid_crossing_weight_matches_hand_computation():
    # gap(t) = rate(x>=t) - rate(x<t)
    #   gap(23) = 13/26 - 11/23 = +1/46
    #   gap(24) = 12/25 - 12/24 = -1/50
    # and gap stays positive for t <= 23, so the first crossing is between
    # grid points 23 and 24 at weight (1/46) / (1/46 + 1/50) = 25/48.
    g = build_grid(_grid_df(WINS_MID), "x", outcome="won", lo=0, hi=48)
    assert g["crossing_weight"] == pytest.approx((23 + 25 / 48) / 48, abs=1e-6)


def test_grid_monotone_has_no_crossing():
    g = build_grid(_grid_df(WINS_LEFT), "x", outcome="won", lo=0, hi=48)
    assert g["crossing_weight"] is None


def test_grid_group_cells_partition_and_score():
    df = _grid_df(WINS_MID)
    df["g"] = ["A"] * 25 + ["B"] * 24
    g = build_grid(df, "x", group="g", outcome="won", lo=0, hi=48)
    p24 = next(p for p in g["points"] if p["t"] == pytest.approx(24.0))
    by = {item["label"]: item for item in p24["groups"]}
    assert (by["A"]["n"], by["B"]["n"]) == (25, 24)
    # A covers x=0..24: at t=24 the only A row above is x=24 (a win) -> 1/1.
    assert by["A"]["share_above"] == pytest.approx(1 / 25)
    assert by["A"]["rate_above"] == pytest.approx(1.0)
    # B covers x=25..48: at t=24 all 24 are above, wins at 25..35 -> 11.
    assert by["B"]["share_above"] == pytest.approx(1.0)
    assert by["B"]["rate_above"] == pytest.approx(11 / 24)


def test_grid_validation_errors():
    df = pd.DataFrame({"x": [1.0] * 3})
    with pytest.raises(ValueError, match="at least 5"):
        build_grid(df, "x")
    with pytest.raises(ValueError, match="Unknown column"):
        build_grid(pd.DataFrame({"y": [1.0] * 6}), "x")
    with pytest.raises(ValueError, match="0 and 1"):
        build_grid(pd.DataFrame({"x": [1.0] * 6, "o": [0, 1, 2] * 2}), "x", outcome="o")
    with pytest.raises(ValueError, match="at least 2 levels"):
        build_grid(pd.DataFrame({"x": [1.0] * 6, "g": ["A"] * 6}), "x", group="g")
    with pytest.raises(ValueError, match="at most 16"):
        build_grid(pd.DataFrame({"x": [1.0] * 20, "g": [f"l{i}" for i in range(20)]}),
                   "x", group="g")


def test_grid_auto_range_uses_quantiles():
    g = build_grid(pd.DataFrame({"x": [float(i) for i in range(100)]}), "x")
    assert g["min"] == pytest.approx(4.95)    # 5th percentile, linear
    assert g["max"] == pytest.approx(94.05)   # 95th percentile: 0.95 * (100-1)


def test_grid_constant_column_still_works():
    g = build_grid(pd.DataFrame({"x": [5.0] * 10, "won": WINS_LEFT[:10]}), "x", outcome="won")
    assert g["max"] > g["min"]
    assert len(g["points"]) == GRID_POINTS


def test_football_grid_matches_pinned_workbench():
    r = fetch_football({}, no_net)
    df = pd.DataFrame(r.rows, columns=r.columns)
    g = football_grid(df)
    assert g["min"] == 40.0 and g["max"] == 64.0 and g["step"] == pytest.approx(0.5)
    assert g["n"] == 760 and g["outcome"] == "won" and g["group"] == "opponent_tier"
    p0 = g["points"][0]
    assert p0["above"]["n"] + p0["below"]["n"] == 760
    assert p0["below"]["n"] > 0  # some teams sat below 40%
    top = g["points"][-1]
    assert top["above"]["n"] > 0  # some teams sat at/above 64%
    tiers = {item["label"] for item in p0["groups"]}
    assert tiers == {"Top 6", "Middle 8", "Bottom 6"}
    assert sum(item["n"] for item in p0["groups"]) == 760
    # The famous flip sits inside the grid (raw +2.517pp, equal-mass -3.978pp).
    assert g["crossing_weight"] is not None
    t = g["min"] + g["crossing_weight"] * g["step"] * (len(g["points"]) - 1)
    assert t == pytest.approx(56.33133119486768, abs=1e-6)


# ---------------------------------------------------------------------------
# Headline profile + CSV round-trip
# ---------------------------------------------------------------------------


def test_headline_shapes():
    df = pd.DataFrame({
        "share": [10.0, 20.0, 30.0, 40.0, 50.0],
        "won": [1, 0, 1, 1, 0],
        "team": ["A", "B", "C", "D", "E"],
    })
    h = headline(df)
    assert h["n"] == 5
    assert h["columns"]["share"]["numeric"] is True
    assert h["columns"]["share"]["median"] == pytest.approx(30.0)
    assert h["columns"]["won"]["binary"] is True
    assert h["columns"]["won"]["share"] == pytest.approx(0.6)
    lo, hi = proportion_confint(3, 5, alpha=0.05, method="wilson")
    assert h["columns"]["won"]["ci"] == pytest.approx([lo, hi])
    assert sorted(c[0] for c in h["columns"]["team"]["levels"]) == ["A", "B", "C", "D", "E"]


def test_csv_round_trip():
    import math

    df = pd.DataFrame({"a": [1, None, 3], "b": ["x", None, "y"]})
    back = pd.read_csv(pd.io.common.BytesIO(to_csv_bytes(df)))
    assert back.shape == (3, 2)
    a = back["a"].tolist()
    assert a[0] == 1.0 and math.isnan(a[1]) and a[2] == 3.0
    assert back["b"].isna().tolist() == [False, True, False]


# ---------------------------------------------------------------------------
# Select (rules + model fallback), offline
# ---------------------------------------------------------------------------


class FakeChat:
    def __init__(self, payload):
        self.payload = payload

    def complete(self, messages, max_tokens=None):
        return self.payload


def test_fast_path_fx_codes_and_names():
    p = fast_path("EUR to USD in 2024, has it moved?")
    assert p.entry_id == "fx-frankfurter"
    assert p.params["base"] == "EUR" and p.params["quote"] == "USD"
    p = fast_path("Has the dollar moved vs the yen in 2024 and 2025?")
    assert (p.params["base"], p.params["quote"]) == ("USD", "JPY")
    p = fast_path("Is the euro weaker lately?")
    assert p.entry_id == "fx-frankfurter" and p.params["base"] == "EUR"
    assert p.params["quote"] == "USD"


def test_fast_path_weather():
    p = fast_path("Was it often above 20 degrees in London last summer?")
    assert p.entry_id == "weather-open-meteo" and p.params["place"] == "London"
    p = fast_path("How warm was Munich in 2024?")
    assert p.params["place"] == "Munich"
    assert str(p.params["start"]).startswith("2024")
    p = fast_path("How has the weather in Reykjavik compared in 2024 vs 2025?")
    assert p.params["place"] == "Reykjavik"
    assert fast_path("forecast for 2024") is None  # not a weather word; do not guess


def test_fast_path_pageviews():
    p = fast_path("How many pageviews does the Artificial intelligence article get each month in 2025?")
    assert p.entry_id == "wikipedia-pageviews"
    assert p.params["article"] == "Artificial intelligence"
    assert p.params["start"].startswith("2025")
    p = fast_path("Views for 'Quantum computing' in 2024?")
    assert p.params["article"] == "Quantum computing"


def test_fast_path_football_and_note():
    p = fast_path("Did high pass share teams beat top tier opponents in the 2015/16 season?")
    assert p.entry_id == "football-pl-2015-16" and p.params == {}
    assert "2015/16" in p.why and "only the" not in p.why
    p = fast_path("Does possession win Premier League games?")
    assert p is None  # Live standings have no possession data. Allow web search.
    assert fast_path("Did possession win Premier League games in 2015?") is None
    assert fast_path("Did possession win Premier League games in 2015-2016?").entry_id == "football-pl-2015-16"
    assert fast_path("Which Premier League club scored most goals this season?").entry_id == "league-standings"


def test_fast_path_rejects_out_of_domain():
    assert fast_path("What was the S&P return in 2024?") is None
    assert fast_path("How do I bake a cake?") is None
    assert fast_path("Tell me about the moon") is None


def test_suggest_falls_back_honestly_without_llm():
    p = suggest(None, "what is the current price of a House in Sydney?")
    assert p.entry_id is None and p.fallback == "monid" and p.matched == "none"
    p = suggest(None, "here is my survey data, what does it say?")
    assert p.fallback == "text"


def test_suggest_model_choice_is_validated():
    p = suggest(FakeChat(
        '{"entry_id": "fx-frankfurter", "params": {"base": "gbp", "quote": "JPY", '
        '"start": "2024-01-01", "end": "2024-06-30"}, "why": "fx", "fallback": "none"}'),
        "How has sterling done against the yen?")
    assert p.entry_id == "fx-frankfurter" and p.matched == "model"
    assert p.params["base"] == "GBP" and p.params["quote"] == "JPY"


def test_suggest_rejects_unknown_model_choice():
    p = suggest(FakeChat('{"entry_id": "nope", "params": {}, "why": "x", "fallback": "monid"}'),
                "random question about markets")
    assert p.entry_id is None and p.fallback == "monid" and p.matched == "model"


def test_suggest_degrades_when_provider_is_down():
    from llm.client import ProviderError

    class Down:
        def complete(self, messages, max_tokens=None):
            raise ProviderError("nope")

    p = suggest(Down(), "what is the price of tickets tonight?")
    assert p.entry_id is None and p.matched == "none"
    assert "unavailable" in p.why

@pytest.mark.parametrize("question", [
    "What were the views on this YouTube video?",
    "Who won the 2026 football World Cup?",
    "Did possession increase win rates in the Premier League in 2024?",
    "How does heat affect football wins?",
    "Which IPL team has the strongest batting lineup?",
    "Which is cheaper: JioHotstar or Netflix in India?",
    "What is the cost of a EUR to USD subscription?",
])
def test_fast_path_does_not_silently_swap_scope(question):
    assert fast_path(question) is None
    assert suggest(None, question).entry_id is None


def test_unprepared_judge_questions():
    from datetime import date
    assert fast_path("Did Barcelona win more with possession in 2015?") is None
    assert fast_path("Predict EUR to USD next month") is None
    assert fast_path("How many people experienced rain delays at Wimbledon?") is None
    assert fast_path("Compare daily temperature in Mumbai and Chennai in 2025") is None
    assert fast_path("What was average rainfall in Chennai in 2025?").params["place"] == "Chennai"
    assert fast_path("How many Wikipedia pageviews did ChatGPT get in 2024?").params["article"] == "ChatGPT"
    p = fast_path("How cold was Ooty last January?")
    assert p.params["place"] == "Ooty"
    assert p.params["start"].month == p.params["end"].month == 1
    assert p.params["end"] <= date.today()


def test_fx_relative_window_and_currency_pair():
    from sources.select import _dates
    start, end = _dates("Compare exchange rates over the last 3 years")
    assert end == sources._today()
    assert 1095 <= (end - start).days <= 1096
    start, end = _dates("Compare the past 6 months")
    assert 181 <= (end - start).days <= 184
    p = fast_path("which is better between Chinese yuan and American dollar right now to buy")
    assert p.entry_id == "fx-frankfurter"
    assert p.params["base"] == "CNY" and p.params["quote"] == "USD"
    assert fast_path("which is better between Chinese euro and American dollar right now to buy") is None

    clarification = suggest(None, "which is better between Chinese euro and American dollar right now to buy")
    assert clarification.entry_id is None and clarification.fallback == "none"
    assert "Chinese yuan" in clarification.why
