"""Catalogue routes: list, suggest (rules + model fallback), fetch (injected
HTTP, never the network in tests), analyze. Plus the public-demo guard's
treatment of the catalogue routes."""
from fastapi.testclient import TestClient
from llm.client import ProviderError
from api import create_app

CATALOGUE_IDS = {"fx-frankfurter", "fx-ranking", "weather-open-meteo", "wikipedia-pageviews", "football-pl-2015-16",
    'crypto-markets', 'food-facts', 'football-players', 'league-standings', 'mlb-players', 'musicbrainz', 'nba-players', 'nfl-players', 'nhl-players', 'team-results', 'tourist-arrivals', 'wikidata', 'world-bank'}


def no_net(url):
    raise AssertionError(f"network call attempted in a test: {url}")


class Boom:
    """A model that fails loudly if the rules path never calls it."""

    def complete(self, messages, max_tokens=None):
        raise AssertionError("the fast path must not call the model")


class Down:
    def complete(self, messages, max_tokens=None):
        raise ProviderError("provider down")


def make_app(tmp_path, llm=None, http=no_net):
    return TestClient(create_app(tmp_path / "cat.sqlite3",
                                  llm_client=llm, http_client=http))


def fx_http(rates, status=200):
    body = {"base": "EUR", "rates": rates}
    def http(url):
        return (status, body)
    return http


# FX daily rates across two calendar years: 2 days in 2023, 3 in 2024.
FX_TWO_YEARS = {
    "2023-01-03": {"USD": 1.11},
    "2023-01-04": {"USD": 1.10},
    "2024-01-02": {"USD": 1.08},
    "2024-01-03": {"USD": 1.09},
    "2024-01-04": {"USD": 1.07},
}


# ---------------------------------------------------------------------------
# GET /catalogue
# ---------------------------------------------------------------------------


def test_catalogue_lists_all_entries(tmp_path):
    client = make_app(tmp_path)
    res = client.get("/catalogue")
    assert res.status_code == 200, res.text
    entries = res.json()["entries"]
    assert {e["id"] for e in entries} == CATALOGUE_IDS
    for e in entries:
        assert e["schema"] and e["provenance"]["publisher"] and e["sufficiency"]["min_rows"] >= 1
        assert e["provenance"]["url"].startswith("https://")
        if e["params"]:
            assert e["params"][0]["type"]
    # The football entry is the pinned one and takes no parameters.
    foot = next(e for e in entries if e["id"] == "football-pl-2015-16")
    assert foot["kind"] == "pinned" and foot["params"] == []
    assert "4b73468fc5b0f1950f9f66fada70ad3a4f9327cb" in foot["provenance"]["url"]


# ---------------------------------------------------------------------------
# POST /catalogue/suggest
# ---------------------------------------------------------------------------


def test_suggest_without_a_model_falls_back_to_the_rules(tmp_path):
    # The reading comes first (brain/); with the model down, the older rule
    # router still proposes a source instead of failing.
    client = make_app(tmp_path, llm=Down())
    res = client.post(
        "/catalogue/suggest",
        json={"question": "Has the euro been weakening against the dollar over the past year?"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["proposal"]["entry_id"] == "fx-frankfurter"
    assert body["proposal"]["matched"] == "rules"
    assert body["proposal"]["params"]["base"] == "EUR"
    assert body["proposal"]["params"]["quote"] == "USD"
    assert {e["id"] for e in body["entries"]} == CATALOGUE_IDS


def test_suggest_falls_back_to_the_model_when_no_rule_matches(tmp_path):
    class WeatherPicker:
        def complete(self, messages, max_tokens=None):
            return (
                '{"entry_id": "weather-open-meteo", "params": {"place": "Cairo", '
                '"start": "2024-06-01", "end": "2024-09-15"}, "why": "a named place", '
                '"fallback": "none"}'
            )

    client = make_app(tmp_path, llm=WeatherPicker())
    res = client.post(
        "/catalogue/suggest",
        json={"question": "Did the Nile flood late last summer?"},
    )
    assert res.status_code == 200, res.text
    prop = res.json()["proposal"]
    assert prop["entry_id"] == "weather-open-meteo" and prop["matched"] == "model"
    assert prop["params"]["place"] == "Cairo"


def test_suggest_rejects_model_choices_that_are_not_entries(tmp_path):
    class Spoof:
        def complete(self, messages, max_tokens=None):
            return '{"entry_id": "not-an-entry", "params": {}, "why": "x", "fallback": "monid"}'

    client = make_app(tmp_path, llm=Spoof())
    res = client.post("/catalogue/suggest", json={"question": "Tell me about quantum tunneling"})
    assert res.status_code == 200, res.text
    prop = res.json()["proposal"]
    assert prop["entry_id"] is None
    assert prop["matched"] == "model"
    assert prop["fallback"] == "monid"


def test_suggest_degrades_honestly_when_the_model_is_down(tmp_path):
    client = make_app(tmp_path, llm=Down())
    res = client.post("/catalogue/suggest", json={"question": "Tell me about quantum tunneling"})
    assert res.status_code == 200, res.text
    prop = res.json()["proposal"]
    assert prop["entry_id"] is None and prop["matched"] == "none"
    assert "unavailable" in prop["why"]


def test_suggest_requires_a_real_question(tmp_path):
    client = make_app(tmp_path, llm=Boom())
    assert client.post("/catalogue/suggest", json={"question": "ab"}).status_code == 422


# ---------------------------------------------------------------------------
# POST /catalogue/fetch (offline: the http callable is always injected)
# ---------------------------------------------------------------------------


def test_fetch_football_is_pinned_and_never_hits_the_network(tmp_path):
    client = make_app(tmp_path, http=no_net)
    res = client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "catalogue:football-pl-2015-16"
    assert body["dataset_id"] and body["session_id"]
    assert body["profile"]["n"] == 760
    assert body["sufficiency"]["ok"] is True
    assert body["entry"]["id"] == "football-pl-2015-16"
    g = body["analysis"]
    assert g["min"] == 40.0 and g["max"] == 64.0
    assert len(g["points"]) == 49
    assert g["outcome"] == "won" and g["group"] == "opponent_tier"
    assert body["analysis_error"] is None


def test_fetch_fx_returns_units_profile_grid_and_sufficiency(tmp_path):
    client = make_app(tmp_path, http=fx_http(FX_TWO_YEARS))
    res = client.post(
        "/catalogue/fetch",
        json={"entry_id": "fx-frankfurter",
              "params": {"base": "EUR", "quote": "USD",
                         "start": "2023-01-01", "end": "2024-01-31"}},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "catalogue:fx-frankfurter"
    assert body["units"] == {"rate": "USD per EUR"}
    assert body["profile"]["n"] == 5
    assert body["sufficiency"]["ok"] is True and body["sufficiency"]["missing"] == []
    assert "frankfurter" in body["meta"]["url"]
    g = body["analysis"]
    assert g["numeric"] == "rate" and g["group"] == "year"
    assert len(g["points"]) == 49
    assert {"2023", "2024"} <= {p["label"] for p in g["points"][0]["groups"]}
    assert body["analysis_error"] is None


def test_fetch_unknown_entry_is_404(tmp_path):
    client = make_app(tmp_path)
    res = client.post("/catalogue/fetch", json={"entry_id": "not-a-source"})
    assert res.status_code == 404
    assert "Unknown source entry" in res.json()["detail"]


def test_fetch_invalid_parameters_are_422(tmp_path):
    client = make_app(tmp_path, http=no_net)
    bad = [
        # Short currency code (the fetcher's validator rejects it).
        {"entry_id": "fx-frankfurter",
         "params": {"base": "EU", "quote": "USD", "start": "2024-01-01", "end": "2024-03-31"}},
        # Range beyond the four-year cap.
        {"entry_id": "fx-frankfurter",
         "params": {"base": "EUR", "quote": "USD", "start": "2018-01-01", "end": "2024-01-01"}},
        # The pinned football entry takes no parameters.
        {"entry_id": "football-pl-2015-16", "params": {"season": "2019"}},
    ]
    for body in bad:
        res = client.post("/catalogue/fetch", json=body)
        assert res.status_code == 422, (body, res.text)


def test_fetch_maps_fetcher_404_to_404(tmp_path):
    client = make_app(tmp_path, http=fx_http({"error": "nope"}, status=404))
    res = client.post(
        "/catalogue/fetch",
        json={"entry_id": "fx-frankfurter",
              "params": {"base": "EUR", "quote": "ZZZ",
                         "start": "2024-01-01", "end": "2024-03-31"}},
    )
    assert res.status_code == 404
    assert "ZZZ" in res.json()["detail"]


def test_fetch_pageviews_404_names_the_page(tmp_path):
    def http(url):
        return (404, {"type": "about:blank"})

    client = make_app(tmp_path, http=http)
    res = client.post(
        "/catalogue/fetch",
        json={"entry_id": "wikipedia-pageviews",
              "params": {"article": "Not A Real Page", "start": "2024-01", "end": "2024-06"}},
    )
    assert res.status_code == 404
    assert "Not A Real Page" in res.json()["detail"]


def test_fetch_stores_the_units(tmp_path):
    client = make_app(tmp_path, http=fx_http(FX_TWO_YEARS))
    body = client.post(
        "/catalogue/fetch",
        json={"entry_id": "fx-frankfurter",
              "params": {"base": "EUR", "quote": "USD",
                         "start": "2023-01-01", "end": "2024-01-31"}},
    ).json()
    # The units are attached to the dataset itself, not just the response.
    assert client.app.state.store.units(body["dataset_id"]) == {"rate": "USD per EUR"}


# ---------------------------------------------------------------------------
# POST /catalogue/analyze
# ---------------------------------------------------------------------------


def test_analyze_a_fetched_dataset(tmp_path):
    client = make_app(tmp_path, http=no_net)
    ds = client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"}).json()
    res = client.post(
        "/catalogue/analyze",
        json={"dataset_id": ds["dataset_id"], "numeric": "share",
              "group": "opponent_tier", "outcome": "won", "lo": 40, "hi": 64},
    )
    assert res.status_code == 200, res.text
    g = res.json()
    assert g["n"] == 760
    assert g["min"] == 40.0 and g["max"] == 64.0
    assert len(g["points"]) == 49
    # The hand-known intersection sits inside the grid.
    assert 0.0 < g["crossing_weight"] < 1.0


def test_analyze_unknown_dataset_is_404(tmp_path):
    client = make_app(tmp_path)
    res = client.post("/catalogue/analyze",
                      json={"dataset_id": "nope", "numeric": "x"})
    assert res.status_code == 404


def test_analyze_unknown_column_is_422(tmp_path):
    client = make_app(tmp_path, http=no_net)
    ds = client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"}).json()
    res = client.post("/catalogue/analyze",
                      json={"dataset_id": ds["dataset_id"], "numeric": "bogus"})
    assert res.status_code == 422
    assert "bogus" in res.json()["detail"]


# ---------------------------------------------------------------------------
# Public-demo guard: reads are free, writes share the hourly allowance,
# JSON bodies are capped at 16 KB.
# ---------------------------------------------------------------------------


def test_guard_catalogue_reads_free_writes_quota_capped(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "2")
    client = TestClient(create_app(tmp_path / "guard.sqlite3",
                                   llm_client=Down(), http_client=no_net))
    # Deterministic reads are free.
    assert client.get("/catalogue").status_code == 200
    assert client.get("/catalogue").status_code == 200

    # The football fetch makes no network call but still costs one allowance.
    foot = client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"})
    assert foot.status_code == 200, foot.text

    # One allowance left: a rules-matched suggest uses it...
    ok = client.post("/catalogue/suggest",
                     json={"question": "Does possession win Premier League games?"})
    assert ok.status_code == 200, ok.text
    # ...and the next write is exhausted.
    used = client.post("/catalogue/suggest",
                       json={"question": "Does possession win Premier League games?"})
    assert used.status_code == 429
    assert "Demo allowance" in used.json()["detail"]

    # A JSON body beyond 16 KB is rejected before it is read.
    big = client.post("/catalogue/fetch",
                      json={"entry_id": "fx-frankfurter", "params": "x" * 20000})
    assert big.status_code == 413

def test_followup_filter_reuses_pinned_dataset(tmp_path):
    client = make_app(tmp_path, http=no_net)
    fetched = client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16", "params": {}}).json()
    ds = fetched["dataset_id"]
    body = {
        "dataset_id": ds, "numeric": "share", "group": "opponent_tier", "outcome": "won",
        "filter_column": "opponent_tier", "filter_value": "Top 6", "lo": 40, "hi": 64,
    }
    res = client.post("/catalogue/analyze", json=body)
    assert res.status_code == 200, res.text
    grid = res.json()
    expected = next(g["n"] for g in fetched["analysis"]["points"][0]["groups"] if g["label"] == "Top 6")
    assert grid["n"] == expected < 760
    assert grid["group"] is None and len(grid["points"]) == 49
    assert client.post("/catalogue/analyze", json={**body, "filter_value": "not a tier"}).status_code == 422
    assert client.post("/catalogue/analyze", json={**body, "filter_column": "wrong"}).status_code == 422
    assert client.post("/catalogue/analyze", json={**body, "filter_value": None}).status_code == 422


def test_catalogue_weather_measure_is_selected_and_validated(tmp_path):
    days = [f"2024-06-{i:02d}" for i in range(1, 7)]
    def weather_http(url):
        return 200, {"daily": {
            "time": days,
            "temperature_2m_mean": [18, 19, 20, 21, 22, 23],
            "temperature_2m_max": [22, 23, 24, 25, 26, 27],
            "temperature_2m_min": [12, 13, 14, 15, 16, 17],
            "precipitation_sum": [0, 1, 2, 3, 4, 5],
        }}
    client = make_app(tmp_path, http=weather_http)
    request = {"entry_id": "weather-open-meteo", "params": {
        "latitude": 51.5, "longitude": 0, "start": "2024-06-01", "end": "2024-06-06",
    }, "numeric": "precipitation_sum"}
    response = client.post("/catalogue/fetch", json=request)
    assert response.status_code == 200, response.text
    assert response.json()["analysis"]["numeric"] == "precipitation_sum"
    assert client.post("/catalogue/fetch", json={**request, "numeric": "date"}).status_code == 422

def test_pinned_demo_survives_live_quota_without_opening_general_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "1")
    monkeypatch.setenv("BREAKPOINT_PINNED_HOURLY", "8")
    app = create_app(tmp_path / "pinned.sqlite3", llm_client=Boom(), http_client=no_net)
    fake = app.state.store.upload(b"share,won,opponent_tier\n50,1,Top 6\n", None)
    client = TestClient(app)
    assert client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"}).status_code == 200
    assert client.post("/catalogue/fetch", json={"entry_id": "fx-frankfurter"}).status_code == 429
    opened = client.post("/demo/football/open", json={})
    assert opened.status_code == 200, opened.text
    snap = opened.json()
    body = {"dataset_id": snap["dataset_id"], "numeric": "share", "group": "opponent_tier", "outcome": "won", "filter_column": "opponent_tier", "filter_value": "Top 6", "lo": 40, "hi": 64}
    filtered = client.post("/demo/football/analyze", json=body)
    assert filtered.status_code == 200, filtered.text
    expected = next(g["n"] for g in snap["analysis"]["points"][0]["groups"] if g["label"] == "Top 6")
    assert filtered.json()["n"] == expected < 760
    assert client.post("/demo/football/analyze", json={**body, "dataset_id": fake["dataset_id"]}).status_code == 422
    assert client.post("/demo/football/analyze", json={**body, "numeric": "won"}).status_code == 422
    assert client.post("/catalogue/analyze", json=body).status_code == 429
    assert client.post("/evidence/search", json={"claim": "test"}).status_code == 429

def test_pinned_demo_has_its_own_bounded_allowance(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    monkeypatch.setenv("BREAKPOINT_EVIDENCE_HOURLY", "1")
    monkeypatch.setenv("BREAKPOINT_PINNED_HOURLY", "2")
    client = TestClient(create_app(tmp_path / "pinned-limit.sqlite3", llm_client=Boom(), http_client=no_net))
    assert client.post("/demo/football/open", json={}).status_code == 200
    assert client.post("/demo/football/open", json={}).status_code == 200
    assert client.post("/demo/football/open", json={}).status_code == 429
    assert client.post("/catalogue/fetch", json={"entry_id": "football-pl-2015-16"}).status_code == 200
