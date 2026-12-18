"""Tests for the discovery planner: playbook loading, plan structure,
area routing, the trick-question flag, LLM gap-fill validation and the
POST /discover/plan route."""

import pytest
from fastapi.testclient import TestClient

from api import create_app
from discovery.playbook import (
    SHAPES,
    PlaybookError,
    load_all,
    load_playbook,
    parse_yaml,
    playbook_files,
)
from discovery.planner import plan, sanity_flags

REQUIRED_KEYS = {"area", "data_need", "queries", "source_types", "fallbacks"}
DATA_NEED_KEYS = {"entities", "measures", "window", "shape", "columns"}


# --------------------------------------------------------------------------
# YAML subset parser
# --------------------------------------------------------------------------

def test_parses_the_subset_used_by_playbooks():
    doc = parse_yaml(
        "# whole-line comment\n"
        "area: demo\n"
        "count: 3\n"
        "ratio: 0.5\n"
        "flag: true\n"
        "empty: null\n"
        "note: \"contains: a colon and # a hash\"\n"
        "items:\n"
        "  - one\n"
        "  - two\n"
        "entries:\n"
        "  - name: first\n"
        "    shapes:\n"
        "      - rankings\n"
        "  - name: second\n"
        "    shapes:\n"
        "      - events\n",
        source="test",
    )
    assert doc["area"] == "demo"
    assert doc["count"] == 3
    assert doc["ratio"] == 0.5
    assert doc["flag"] is True
    assert doc["empty"] is None
    assert doc["note"] == "contains: a colon and # a hash"
    assert doc["items"] == ["one", "two"]
    assert doc["entries"] == [
        {"name": "first", "shapes": ["rankings"]},
        {"name": "second", "shapes": ["events"]},
    ]


@pytest.mark.parametrize("text, fragment", [
    ("area: x\n\tbad: 1\n", "tab"),
    ("area: x\narea: y\n", "duplicate key"),
    ("note: \"unterminated\n", "unterminated"),
    ("- just\n- a list\n", "top level must be a mapping"),
    ("area: x\n  nested: bad\n", "unexpected indentation"),
])
def test_parser_rejects_out_of_subset(text, fragment):
    with pytest.raises(PlaybookError) as excinfo:
        parse_yaml(text, source="test")
    assert fragment in str(excinfo.value)


# --------------------------------------------------------------------------
# every playbook loads and is complete
# --------------------------------------------------------------------------

def test_there_is_a_playbook_for_every_required_area():
    areas = {doc["area"] for doc in load_all().values()}
    required = {
        "sports", "money-currencies", "crypto", "stocks-companies", "economy",
        "food-cooking", "travel-places", "weather-climate", "music", "film-tv",
        "games", "tech-products", "social-creators", "health-fitness",
        "education", "jobs-salaries", "housing", "transport",
        "politics-elections", "world-news-conflict", "science",
        "population-countries", "_generic",
    }
    assert required <= areas


def test_every_playbook_file_loads_and_is_complete():
    files = playbook_files()
    assert len(files) >= 23
    for path in files:
        doc = load_playbook(path)  # raises PlaybookError when incomplete
        assert doc["area"]
        assert doc["label"]
        for entry in doc["source_types"]:
            assert entry["rank"] >= 1
        for entity in doc["entities"]:
            assert set(entity["shapes"]) <= set(SHAPES)


def test_generic_playbook_exists_and_is_lenient():
    generic = load_all()["_generic"]
    assert generic["primary_entity"] == ""
    assert generic["data_need"]["columns"]


# --------------------------------------------------------------------------
# plan() structure
# --------------------------------------------------------------------------

@pytest.mark.parametrize("question", [
    "Over the past 3 seasons, has LeBron James been worse than Victor Wembanyama?",
    "What is the population of Ireland compared with Denmark?",
    "Which laptop has the best battery life per euro?",
    "Is there data on how many bridge tolls there are in Scotland?",
])
def test_plan_structure(question):
    result = plan(question)
    assert REQUIRED_KEYS <= set(result)
    assert set(result["data_need"]) == DATA_NEED_KEYS
    assert isinstance(result["area"], str) and result["area"]
    assert isinstance(result["data_need"]["entities"], list)
    assert isinstance(result["data_need"]["measures"], list)
    assert isinstance(result["data_need"]["window"], str)
    assert result["data_need"]["shape"] in SHAPES
    assert isinstance(result["data_need"]["columns"], list)
    assert result["data_need"]["columns"]
    assert result["queries"] and all(isinstance(q, str) and q for q in result["queries"])
    assert result["source_types"] and all(isinstance(s, str) for s in result["source_types"])
    assert result["fallbacks"] and all(isinstance(f, str) for f in result["fallbacks"])
    assert isinstance(result["flags"], list)
    # sources[] carries the ranked detail the /discover page consumes (ops 024).
    assert result["sources"]
    for source in result["sources"]:
        assert {"rank", "type", "examples", "finds"} <= set(source)
    ranks = [source["rank"] for source in result["sources"]]
    assert ranks == sorted(ranks) == list(range(1, len(ranks) + 1))


def test_queries_come_from_the_need_not_the_question():
    result = plan("Over the past 3 seasons, has LeBron James been worse than Victor Wembanyama?")
    joined = " ".join(result["queries"]).lower()
    assert "lebron james" in joined
    assert any("table" in q or "statistics" in q or "list" in q for q in result["queries"])


# --------------------------------------------------------------------------
# area routing
# --------------------------------------------------------------------------

@pytest.mark.parametrize("area", sorted(set(load_all()) - {"_generic"}))
def test_typical_questions_route_to_their_own_area(area):
    doc = load_all()[area]
    for question in doc["typical_questions"][:2]:
        assert plan(question)["area"] == area, f"{area}: {question!r}"


def test_unroutable_question_falls_back_to_generic():
    assert plan("What do the numbers say about things?")["area"] == "_generic"


# --------------------------------------------------------------------------
# the trick question and sanity flags
# --------------------------------------------------------------------------

TRICK = "Which is better between the Chinese euro and American dollar right now to buy?"


def test_trick_question_is_flagged_not_repaired():
    result = plan(TRICK)
    assert result["flags"], "the Chinese euro must be flagged"
    assert any("chinese euro" in flag.lower() for flag in result["flags"])
    # Flagged, but still a usable plan: the real comparison remains searchable.
    assert result["area"] == "money-currencies"
    assert result["queries"]
    assert result["data_need"]["window"] == "current"


def test_valid_currency_questions_are_not_flagged():
    for question in [
        "Which currency is doing well right now?",
        "Should I bring euros or dollars to my trip?",
        "What is the exchange rate of the euro against the dollar?",
        "Is the Swiss franc strong this year?",
    ]:
        assert sanity_flags(question) == [], question


# --------------------------------------------------------------------------
# must-pass questions
# --------------------------------------------------------------------------

def test_must_pass_lebron_vs_wembanyama():
    result = plan("Over the past 3 seasons, has LeBron James been worse than Victor Wembanyama?")
    assert result["area"] == "sports"
    assert result["data_need"]["window"] == "past 3 seasons"
    assert result["data_need"]["shape"] == "over time"
    entities = " ".join(result["data_need"]["entities"]).lower()
    assert "lebron james" in entities
    assert "wembanyama" in entities


def test_must_pass_irish_weekend_meal():
    result = plan("What's the best meal to cook in an Irish home on the weekends?")
    assert result["area"] == "food-cooking"
    assert result["data_need"]["shape"] == "rankings"
    joined = " ".join(result["queries"]).lower()
    assert "irish" in joined
    assert "meal" in joined or "dish" in joined


def test_must_pass_claude_vs_gemini_subs():
    result = plan("Is Claude premium more efficient than 3 Gemini Pro subs together?")
    assert result["area"] == "tech-products"
    entities = " ".join(result["data_need"]["entities"]).lower()
    assert "claude" in entities
    assert "gemini pro" in entities
    assert result["data_need"]["shape"] == "rankings"


def test_must_pass_currency_doing_well():
    result = plan("Which currency is doing well right now?")
    assert result["area"] == "money-currencies"
    assert result["data_need"]["window"] == "current"
    assert result["flags"] == []
    assert result["source_types"]


# --------------------------------------------------------------------------
# LLM gap-fill: validated, never trusted
# --------------------------------------------------------------------------

class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    def complete(self, messages, max_tokens=None):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


GENERIC_QUESTION = "Do squirrels gather more acorns in autumn than in spring?"


def test_llm_can_route_a_generic_question_to_a_known_area():
    llm = FakeLLM('{"area": "weather-climate", "data_need": {"entities": [], '
                  '"measures": [], "window": "", "shape": "over time", "columns": []}, '
                  '"queries": [], "source_types": [], "fallbacks": []}')
    result = plan(GENERIC_QUESTION, llm=llm)
    assert llm.calls == 1
    assert result["area"] == "weather-climate"
    # Rebuilt from the playbook, not taken verbatim from the LLM.
    doc = load_all()["weather-climate"]
    expected = [entry["type"] for entry in sorted(doc["source_types"], key=lambda e: e["rank"])]
    assert result["source_types"] == expected


def test_llm_invalid_output_falls_back_to_rules():
    llm = FakeLLM("sorry, I cannot help with that")
    result = plan(GENERIC_QUESTION, llm=llm)
    assert result["area"] == "_generic"
    assert result["queries"]


def test_llm_unknown_area_keeps_validated_generic_plan():
    llm = FakeLLM('{"area": "squirrel-studies", "data_need": {"entities": ["squirrels"], '
                  '"measures": ["diet"], "window": "winter vs summer", "shape": "rankings", '
                  '"columns": ["season", "food"]}, '
                  '"queries": ["squirrel diet Dublin table"], '
                  '"source_types": ["Urban ecology studies"], "fallbacks": ["Try park survey data"]}')
    result = plan(GENERIC_QUESTION, llm=llm)
    assert result["area"] == "_generic"
    assert result["data_need"]["shape"] in SHAPES
    assert result["queries"] == ["squirrel diet Dublin table"]


def test_llm_bad_shape_is_rejected():
    llm = FakeLLM('{"area": "sports", "data_need": {"entities": [], "measures": [], '
                  '"window": "", "shape": "vibes", "columns": []}, '
                  '"queries": [], "source_types": [], "fallbacks": []}')
    result = plan(GENERIC_QUESTION, llm=llm)
    # Rejected whole: rules-only generic plan comes back.
    assert result["area"] == "_generic"


def test_llm_provider_error_is_survivable():
    llm = FakeLLM(RuntimeError("Configure LLM_BASE_URL, LLM_API_KEY and LLM_MODEL."))
    result = plan(GENERIC_QUESTION, llm=llm)
    assert result["area"] == "_generic"


def test_llm_never_clears_rule_flags():
    llm = FakeLLM('{"area": "money-currencies", "data_need": {"entities": [], '
                  '"measures": [], "window": "", "shape": "rankings", "columns": []}, '
                  '"queries": [], "source_types": [], "fallbacks": []}')
    result = plan(TRICK, llm=llm)
    assert result["flags"]


# --------------------------------------------------------------------------
# the route
# --------------------------------------------------------------------------

def test_discover_plan_route(tmp_path):
    with TestClient(create_app(tmp_path / "discover.sqlite3")) as client:
        response = client.post("/discover/plan",
                               json={"question": "Which currency is doing well right now?"})
        assert response.status_code == 200
        body = response.json()
        assert body["area"] == "money-currencies"
        assert set(body["data_need"]) == DATA_NEED_KEYS
        assert body["queries"] and body["source_types"] and body["fallbacks"]


def test_discover_plan_route_rejects_short_questions(tmp_path):
    with TestClient(create_app(tmp_path / "discover2.sqlite3")) as client:
        assert client.post("/discover/plan", json={"question": "hi"}).status_code == 422
        assert client.post("/discover/plan", json={}).status_code == 422


def test_existing_routes_still_work(tmp_path):
    with TestClient(create_app(tmp_path / "discover3.sqlite3")) as client:
        assert client.get("/healthz").json() == {"ok": True}
        assert client.get("/methods").status_code == 200