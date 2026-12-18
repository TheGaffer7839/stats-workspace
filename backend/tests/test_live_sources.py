"""Real responses clipped to the rows and fields used by each adapter. Never connect."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import create_app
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
    ("musicbrainz", {}, ["artist.json", "albums.json"], "Coldplay"),
    ("wikidata", {"properties": "P1082,P2046"}, ["facts.json"], "United States"),
]


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(sports, "current", lambda league: 2026)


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
        "league-standings", {"league": league}, replay([sample + ".csv"])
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
            "fewest",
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
            tmp_path / "demo.sqlite", llm_client=object(), http_client=replay(files)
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
    p = fast_path(
        "Over the past 3 seasons, has LeBron James been worse than Victor Wembanyama?"
    )
    assert p.params == {
        "season": 2025,
        "seasons": 3,
        "players": "LeBron James,Victor Wembanyama",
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
    assert fast_path("MLB results for NYY this season").params["team"] == "NYY"
    assert fast_path("Which NFL player has the most sacks?").params["unit"] == "defense"
    assert fast_path("World Bank tourist arrivals 2018").params["year"] == 2018
    assert fast_path("GDP per capita in 2024").params["indicator"] == "NY.GDP.PCAP.CD"
    assert fast_path("Wikidata Q30 P1082 P2046").params["properties"] == "P1082,P2046"
