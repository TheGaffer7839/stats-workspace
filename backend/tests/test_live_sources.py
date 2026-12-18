"""Real responses clipped to the rows and fields used by each adapter. Never connect."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import create_app
from llm.client import ProviderError
from sources import EXTRA, fetch_entry, public, sports
from sources.select import fast_path

SAMPLES = Path(__file__).parent / "live_samples"
CASES = [
    ("league-standings", {}, ["nba.csv"], "Denver Nuggets"),
    ("team-results", {}, ["nba.csv"], "Atlanta Hawks"),
    ("nba-players", {}, ["nba-stats.csv"], "Victor Wembanyama"),
    ("nfl-players", {}, ["nfl-stats.csv"], "Aaron Rodgers"),
    ("nhl-players", {}, ["nhl-stats.csv"], "Jordan Staal"),
    ("mlb-players", {}, ["mlb-stats.csv"], "Aaron Judge"),
    ("football-players", {}, ["football-stats.csv"], "Leeds United"),
    ("world-bank", {"year": 2025}, ["country.json", "wbpop.json"], "Afghanistan"),
    ("tourist-arrivals", {}, ["arrivals.html"], "France"),
    ("crypto-markets", {}, ["markets.json"], "Bitcoin"),
    ("food-facts", {"barcodes": "3017620422003"}, ["food.json"], "Nutella"),
    ("musicbrainz", {"artist": "Coldplay"}, ["artist.json", "albums.json"], "Coldplay"),
    ("wikidata", {"properties": "P1082,P2046"}, ["facts.json"], "United States"),
]


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(sports, "current", lambda league: 2026)


class NoModel:
    """No model available: suggest falls back to the rule router."""

    def complete(self, messages, max_tokens=None):
        raise ProviderError("no model in tests")


def replay(files):
    items = iter(files)

    def get(url):
        assert url.startswith("https://")
        file = next(items)
        body = (SAMPLES / file).read_text()
        return 200, json.loads(body) if file.endswith(".json") else body

    return get


def test_examples_and_coverage():
    assert {e.id for e in EXTRA} == {k for k, *_ in CASES}
    for e in EXTRA:
        p = fast_path(e.example)
        assert p and p.entry_id == e.id, e.example
        e.params.model_validate(p.params)
        assert public(e)["shape"] and public(e)["provenance"]["attribution"]


@pytest.mark.parametrize("entry,params,files,expected", CASES)
def test_recorded(entry, params, files, expected):
    result = fetch_entry(entry, params, replay(files))
    assert any(expected in r for r in result.rows)
    assert result.columns == [
        c["name"] for e in EXTRA if e.id == entry for c in e.schema
    ]
    assert result.meta["newest"] or entry == "wikidata"
    if entry == "world-bank":
        assert len(result.rows) == 2  # no aggregates
    if entry == "nba-players":
        assert result.rows[0][4] == 17.5


@pytest.mark.parametrize(
    "league,sample",
    [("NHL", "hockey"), ("NFL", "nfl"), ("EPL", "football"), ("MLB", "baseball")],
)
def test_splits(league, sample):
    table = fetch_entry(
        "league-standings",
        {"league": league},
        replay(
            [sample + ".csv"]
            + ([] if league == "EPL" else [league.lower() + "-teams.csv"])
        ),
    )
    records = [dict(zip(table.columns, r)) for r in table.rows]
    assert sum(r["home_played"] for r in records) == 3
    assert sum(r["home_conceded"] for r in records) == sum(
        r["away_scored"] for r in records
    )
    assert sum(r["wins"] for r in records) == sum(r["losses"] for r in records)


@pytest.mark.parametrize(
    "question,files,word",
    [
        (
            "Which NBA team has the best home record this season?",
            ["nba.csv"],
            "win percentage",
        ),
        (
            "Which Premier League team concedes the fewest goals at home this season?",
            ["football.csv"],
            "Lowest",
        ),
        ("Which country gets the most tourists?", ["arrivals.html"], "France"),
        (
            "NBA LeBron James vs Victor Wembanyama this season",
            ["nba-stats.csv"],
            "per game",
        ),
    ],
)
def test_answer(tmp_path, question, files, word):
    with TestClient(
        create_app(
            tmp_path / "demo.sqlite", llm_client=NoModel(), http_client=replay(files)
        )
    ) as client:
        p = client.post("/catalogue/suggest", json={"question": question}).json()[
            "proposal"
        ]
        assert p["matched"] == "rules"
        dataset = client.post(
            "/catalogue/fetch", json={"entry_id": p["entry_id"], "params": p["params"]}
        ).json()
        answer = client.post(
            f"/datasets/{dataset['dataset_id']}/answer", json={"question": question}
        ).json()
        assert answer["status"] == "answered" and word in answer["headline"]


def test_completed_seasons_and_injection():
    p = fast_path("Compare NBA player rebounds over the past three seasons")
    assert p.params == {
        "season": 2025,
        "seasons": 3,
    }
    with pytest.raises(ValidationError):
        fetch_entry(
            "wikidata", {"properties": "P31 } SERVICE <https://invalid> {"}, replay([])
        )


def test_missing_nutrient_is_json_null():
    import pandas as pd

    from sources.summaries import summary

    output = summary("Recorded", pd.DataFrame({"sugars": [1.0, None]}))
    assert json.loads(json.dumps(output, allow_nan=False))["table"]["rows"] == [
        [1.0],
        [None],
    ]


def test_rules_keep_requested_dates_and_scope():
    assert fast_path("La Liga standings last season").params == {
        "league": "La Liga",
        "season": 2025,
    }
    assert (
        fast_path(
            "MLB results for NYY this season", replay(["baseball.csv", "mlb-teams.csv"])
        ).params["team"]
        == "New York Yankees (NYY)"
    )
    assert fast_path("Which NFL player has the most sacks?").params["unit"] == "defense"
    assert fast_path("World Bank tourist arrivals 2018").params["year"] == 2018
    assert fast_path("GDP per capita in 2024").params["indicator"] == "NY.GDP.PCAP.CD"
    assert fast_path("Wikidata Q30 P1082 P2046").params["properties"] == "P1082,P2046"


def test_infer_league_from_roster_and_validate_both_players():
    # The input is a roster projection, independent of any names in the UI.
    from sources.names import mentions

    roster = "firstName,lastName\nMárta,Finch\nJune,River\n"
    q = "Compare Marta Finch and June River on rebounds"
    p = fast_path(q, lambda url: (200, roster))
    assert p.entry_id == "nba-players"
    assert p.params["players"] == "Márta Finch,June River"
    assert mentions("River", ["June River", "May River"], "player") is None
    with pytest.raises(sports.SourceFetchError):
        fetch_entry(p.entry_id, p.params, replay(["nba-stats.csv"]))


def test_specific_team_beats_league_leader():
    import pandas as pd

    from sources.summaries import describe

    result = fetch_entry("league-standings", {}, replay(["nba.csv"]))
    table = pd.DataFrame(result.rows, columns=result.columns)
    a = describe(table, "Away record for Dallas Mavericks in the NBA")
    assert "Dallas Mavericks" in a["headline"] and "0–1" in a["headline"]
    assert (
        describe(table, "Away record for Unknown Town in the NBA")["status"]
        == "missing"
    )


def test_arrival_scope_and_direction():
    import pandas as pd

    from sources.summaries import describe

    result = fetch_entry("tourist-arrivals", {"year": 2024}, replay(["arrivals.html"]))
    table = pd.DataFrame(result.rows, columns=result.columns)
    a = describe(table, "Tourism in Spain versus Japan in 2024")
    assert (
        "Spain" in a["headline"]
        and "Japan" in a["headline"]
        and "France" not in a["headline"]
    )
    assert describe(table, "Tourism in a missing place")["status"] == "missing"
    assert (
        describe(table, "Lowest tourist arrivals")["table"]["rows"][0][1]
        == table.arrivals.min()
    )


def test_shooting_denominator_is_attempts():
    import pandas as pd

    from sources.summaries import describe

    result = fetch_entry("nba-players", {}, replay(["nba-stats.csv"]))
    table = pd.DataFrame(result.rows, columns=result.columns)
    a = describe(table, "Which NBA player has the highest free throw percentage?")
    assert a["table"]["rows"][0][1] == pytest.approx(100 * 13 / 14)
    assert "free_throw_attempts" in a["table"]["columns"]


def test_club_prefix_conflict_and_exact_match():
    from sources.names import mentions

    clubs = ["Riverside", "Heights"]
    assert mentions("road record of River Heights", clubs, "team") is None
    assert mentions("road record of Riverside", clubs, "team") == ["Riverside"]


def test_window_without_league_or_metric_uses_real_roster():
    roster = "firstName,lastName\nAva,Bell\nJohn,Oak\n"
    p = fast_path(
        "Across the past 3 seasons was Ava Bell better than John Oak?",
        lambda url: (200, roster),
    )
    assert p.params["players"] == "Ava Bell,John Oak"
    assert p.params["seasons"] == 3


def test_ui_examples_never_sent_to_selector(monkeypatch):
    from sources import select

    def capture(client, model, instruction, payload, limit):
        assert payload["entries"]
        assert all("example" not in entry for entry in payload["entries"])
        return model(entry_id=None, why="checked")

    monkeypatch.setattr(select, "structured", capture)
    assert select.suggest(object(), "Unclassified request").why == "checked"
