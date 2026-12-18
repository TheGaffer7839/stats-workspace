"""Understand-first pipeline: interpreter validation, depth logic, catalogue
matching by columns, quick facts computed in Python, and the routes that now
go through the reading. A scripted model stands in for the LLM: it answers by
which step is asking, never by the question's wording."""
import json
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import create_app
from brain import quick
from brain.interpret import Interpretation, blocking, interpret, spelling_flags, validate, Entity
from brain.routes import READINGS, fill_window, tidy_numbers, group_column
from brain.source import score_table
from llm.client import ProviderError
from sources import get_entry

TODAY = date(2026, 12, 18)


def reading(**over):
    base = {
        "restatement": "The value asked about.",
        "category": "money-currencies",
        "depth": "quick fact",
        "entities": [],
        "measure": "exchange rate",
        "unit": None,
        "time": {"asked": "", "chosen": "latest available", "default_used": True},
        "comparison": "lookup",
        "shape": "over time",
        "issues": [],
        "need": {"row": "day", "columns": ["date", "rate"]},
    }
    base.update(over)
    return base


class Scripted:
    """Answers each pipeline step from a script keyed by the step's instruction."""

    def __init__(self, interpretation=None, choice=None, point=None):
        self.script = {"You read questions": interpretation, "Pick the one catalogue entry": choice,
                       "Find where the sources": point}
        self.calls = []

    def complete(self, messages, max_tokens=None):
        system = messages[0]["content"]
        for key, value in self.script.items():
            if system.startswith(key):
                self.calls.append(key)
                if value is None:
                    raise ProviderError("not scripted")
                return json.dumps(value)
        raise ProviderError("unexpected step")


def no_net(url):
    raise AssertionError(f"network call attempted in a test: {url}")


def app(tmp_path, llm, http=no_net):
    READINGS.items.clear()
    return TestClient(create_app(tmp_path / "brain.sqlite3", llm_client=llm, http_client=http))


# ---------------------------------------------------------------------------
# Interpreter validation: rules validate and flag, never decide meaning
# ---------------------------------------------------------------------------


def test_interpret_returns_the_models_reading_validated():
    item = interpret(Scripted(reading(entities=[{"name": "Japanese yen", "kind": "currency", "status": "real"}])),
                     "How many yen is a pound worth?", today=TODAY)
    assert item.category == "money-currencies" and item.depth == "quick fact"
    assert item.issues == []


def test_invalid_model_output_twice_is_a_provider_error():
    with pytest.raises(ProviderError):
        interpret(Scripted({"restatement": "x"}), "anything at all", today=TODAY)


def test_unknown_area_falls_back_to_generic_and_dates_are_ordered():
    item = Interpretation.model_validate_json(json.dumps(reading(
        category="astrology", time={"asked": "2019 to 2017", "chosen": "2017–2019", "default_used": False,
                                    "start": "2019-12-31", "end": "2017-01-01"})))
    out = validate(item, "a question", today=TODAY)
    assert out.category == "_generic"
    assert out.time.start < out.time.end


def test_future_window_is_flagged_as_forecast_and_blocks_sourcing():
    item = Interpretation.model_validate_json(json.dumps(reading(
        time={"asked": "next month", "chosen": "next month", "default_used": False,
              "start": (TODAY + timedelta(days=14)).isoformat(), "end": (TODAY + timedelta(days=44)).isoformat()})))
    out = validate(item, "a question about next month", today=TODAY)
    assert [i.kind for i in out.issues] == ["forecast"]
    assert blocking(out)


def test_nonexistent_entity_is_said_out_loud():
    item = Interpretation.model_validate_json(json.dumps(reading(
        entities=[{"name": "Freedonia", "kind": "country", "status": "nonexistent", "note": "a film country"}])))
    out = validate(item, "What is the GDP of Freedonia?", today=TODAY)
    assert out.issues[0].kind == "nonexistent" and "Freedonia" in out.issues[0].message
    assert blocking(out)


def test_known_impossible_currency_rule_still_flags():
    out = validate(Interpretation.model_validate_json(json.dumps(reading())),
                   "What is the rate of the Chinese euro against the dollar?", today=TODAY)
    assert any(i.kind == "nonexistent" for i in out.issues)


def test_misspelled_name_is_flagged_not_silently_repaired():
    flags = spelling_flags("whats the populaton of norwy", [Entity(name="Norway", kind="country", status="real")])
    assert flags and flags[0].kind == "typo" and "norwy" in flags[0].message


def test_nicknames_and_exact_names_are_not_typos():
    assert spelling_flags("how many points did mo score", [Entity(name="Mohamed Salah", kind="person", status="real")]) == []
    assert spelling_flags("population of Norway", [Entity(name="Norway", kind="country", status="real")]) == []


# ---------------------------------------------------------------------------
# Depth logic
# ---------------------------------------------------------------------------


DAYS = [(date.today() - timedelta(days=n)).isoformat() for n in (4, 3, 2)]
FX = {"base": "GBP", "rates": {DAYS[0]: {"JPY": 205.5}, DAYS[1]: {"JPY": 206.0}, DAYS[2]: {"JPY": 207.25}}}


def fx_http(url):
    assert "frankfurter" in url
    return 200, FX


def fx_reading(depth):
    return reading(depth=depth, restatement="How many Japanese yen one British pound buys.",
                   entities=[{"name": "British pound", "kind": "currency", "status": "real"},
                             {"name": "Japanese yen", "kind": "currency", "status": "real"}],
                   comparison="lookup" if depth == "quick fact" else "over time")


FX_CHOICE = {"entry_id": "fx-frankfurter", "measure_column": "rate", "params": {"base": "GBP", "quote": "JPY"},
             "covers": "fully", "why": "Daily GBP to JPY rates."}


def test_quick_fact_is_one_line_with_a_python_number_and_offers(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("quick fact"), FX_CHOICE), fx_http)
    r = client.post("/brain/interpret", json={"question": "yen per pound today?"}).json()
    assert r["reading"]["depth"] == "quick fact"
    s = client.post("/brain/source", json={"question": "yen per pound today?", "reading": r["reading"]}).json()
    assert s["route"] == "catalogue" and s["catalogue"]["entry_id"] == "fx-frankfurter"
    # Required dates come from the reading's window; a quick fact looks back far enough to find a value.
    assert s["catalogue"]["params"]["start"] < s["catalogue"]["params"]["end"]
    a = client.post("/brain/answer", json={"source_id": s["source_id"]}).json()
    assert a["status"] == "answered"
    assert "207.25" in a["line"] and DAYS[2] in a["line"]
    assert 2 <= len(a["offers"]) <= 3 and any(o["kind"] == "trend" for o in a["offers"])
    assert a["source"]["name"].startswith("Currency exchange rates")


def test_analysis_depth_hands_over_to_the_existing_answer_path(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("analysis"), FX_CHOICE), fx_http)
    r = client.post("/brain/interpret", json={"question": "has the pound gained on the yen?"}).json()
    s = client.post("/brain/source", json={"question": "has the pound gained on the yen?", "reading": r["reading"]}).json()
    a = client.post("/brain/answer", json={"source_id": s["source_id"]}).json()
    assert a["status"] == "analysis" and a["next"]["kind"] == "catalogue"
    assert a["next"]["numeric"] == "rate"


def test_a_chosen_depth_overrides_the_reading(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("quick fact")), fx_http)
    r = client.post("/brain/interpret", json={"question": "yen per pound", "depth": "analysis"}).json()
    assert r["reading"]["depth"] == "analysis"


def test_blocking_reading_stops_before_any_source(tmp_path):
    bad = reading(entities=[{"name": "Freedonia", "kind": "country", "status": "nonexistent"}])
    model = Scripted(bad)
    client = app(tmp_path, model)
    r = client.post("/brain/interpret", json={"question": "GDP of Freedonia"}).json()
    assert r["reading"]["blocking"]
    s = client.post("/brain/source", json={"question": "GDP of Freedonia", "reading": r["reading"]}).json()
    assert s["route"] == "missing" and "Freedonia" in s["missing"]["message"]
    a = client.post("/brain/answer", json={"source_id": s["source_id"]}).json()
    assert a["status"] == "missing"
    assert "Pick the one catalogue entry" not in model.calls


def test_a_choice_with_a_column_the_entry_lacks_falls_back_to_its_primary_measure(tmp_path):
    choice = dict(FX_CHOICE, measure_column="volume")
    client = app(tmp_path, Scripted(fx_reading("analysis"), choice), fx_http)
    r = client.post("/brain/interpret", json={"question": "pound vs yen"}).json()
    s = client.post("/brain/source", json={"question": "pound vs yen", "reading": r["reading"]}).json()
    assert s["catalogue"]["measure_column"] == "rate"


def test_tampered_reading_is_rejected(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("quick fact")))
    s = client.post("/brain/source", json={"question": "anything", "reading": {"depth": "everything"}})
    assert s.status_code == 422


# ---------------------------------------------------------------------------
# Existing contracts now go through the reading
# ---------------------------------------------------------------------------


def test_catalogue_suggest_uses_the_reading_and_column_match(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("analysis"), FX_CHOICE))
    body = client.post("/catalogue/suggest", json={"question": "has the pound gained on the yen?"}).json()
    assert body["proposal"]["entry_id"] == "fx-frankfurter" and body["proposal"]["matched"] == "model"
    assert body["proposal"]["params"]["base"] == "GBP"
    assert body["reading"]["restatement"].startswith("How many Japanese yen")


def test_discover_plan_keeps_its_shape_and_carries_the_reading(tmp_path):
    client = app(tmp_path, Scripted(reading(category="sports", measure="majors won", shape="rankings",
                                            entities=[{"name": "Some Golfer", "kind": "person", "status": "real"}],
                                            need={"row": "player", "columns": ["player", "majors"]})))
    plan = client.post("/discover/plan", json={"question": "who has won more majors?"}).json()
    assert {"area", "label", "data_need", "queries", "source_types", "sources", "fallbacks", "flags"} <= plan.keys()
    assert plan["area"] == "sports" and plan["data_need"]["columns"] == ["player", "majors"]
    assert plan["reading"]["category"] == "sports"


def test_answer_route_uses_a_cached_reading_without_calling_the_model(tmp_path):
    model = Scripted(reading(category="economy", depth="quick fact", measure="score", comparison="rank",
                             direction="lowest", need={"row": "team", "columns": ["team", "score"]}))
    client = app(tmp_path, model)
    client.post("/brain/interpret", json={"question": "which team scored lowest?"})
    calls = len(model.calls)
    csv = "team,score\nAlpha,10\nBeta,4\nGamma,7\nDelta,12\nEpsilon,9\n"
    ds = client.post("/datasets", files={"file": ("t.csv", csv, "text/csv")}).json()["dataset_id"]
    a = client.post(f"/datasets/{ds}/answer", json={"question": "which team scored lowest?"}).json()
    assert a["status"] == "answered" and "Beta" in a["headline"] and "4" in a["headline"]
    assert len(model.calls) == calls


# ---------------------------------------------------------------------------
# Python computes every number
# ---------------------------------------------------------------------------


def item(**over):
    return Interpretation.model_validate_json(json.dumps(reading(**over)))


TABLE = pd.DataFrame({"country": ["Niger", "Nigeria", "Chad", "Mali"], "year": [2025] * 4,
                      "value": [27.0, 232.7, 19.3, 24.5]})


def test_exact_names_beat_prefixes():
    fact = quick.frame_fact(TABLE, {"value": "million people"}, item(
        measure="population", entities=[{"name": "Niger", "kind": "country", "status": "real"}]), "value")
    assert fact["kind"] == "lookup" and "Niger" in fact["line"] and "27 million" in fact["line"]


def test_versus_gap_is_computed():
    fact = quick.frame_fact(TABLE, {}, item(measure="population", comparison="versus", entities=[
        {"name": "Chad", "kind": "country", "status": "real"}, {"name": "Mali", "kind": "country", "status": "real"}]), "value")
    assert fact["kind"] == "versus" and "higher by 5.2" in fact["line"]


def test_rank_respects_direction():
    fact = quick.frame_fact(TABLE, {}, item(measure="population", comparison="rank", direction="lowest"), "value")
    assert fact["line"].startswith("Lowest population") and "Chad" in fact["line"]


def test_web_sentence_cannot_smuggle_numbers():
    it = item(restatement="Distance from the planet to its star.")
    assert quick._sentence("It is {value}, about 12 light minutes.", "228 million km", it, "how far?") \
        == "Distance from the planet to its star: 228 million km."
    assert quick._sentence("On average it is {value} away.", "228 million km", it, "how far?") \
        == "On average it is 228 million km away."


def test_web_quote_must_exist_in_the_passage():
    docs = [{"url": "https://example.org/p", "title": "P", "text": "The planet orbits at 1.52 AU from its star on average."}]
    it = item(measure="orbit distance", entities=[{"name": "planet", "kind": "other", "status": "real"}])
    made_up = Scripted(point={"found": "passage", "passage": 0, "quote": "2.1 AU", "sentence": "It is {value}."})
    assert quick.web_fact(made_up, it, "how far?", [], docs) is None
    real = Scripted(point={"found": "passage", "passage": 0, "quote": "1.52 AU", "sentence": "It orbits at {value}."})
    assert quick.web_fact(real, it, "how far?", [], docs)["line"] == "It orbits at 1.52 AU."


def test_web_table_scoring_requires_the_named_thing():
    rows = [["Team", "Wins", "Losses"], ["Hawks", "40", "42"], ["Owls", "50", "32"]]
    need = {"columns": ["team", "wins"], "measure": "wins", "entities": ["Owls"], "depth": "quick fact",
            "window": "2024"}
    assert score_table(rows, need)[0] > 0
    assert score_table(rows, dict(need, entities=["Falcons"]))[0] == 0


def test_tidy_numbers_moves_percent_to_the_header():
    out = tidy_numbers([["Year", "Volatility"], ["2024", "45.1%"], ["2025", "38%"]])
    assert out[0] == ["Year", "Volatility (%)"] and out[1] == ["2024", "45.1"]


def test_group_column_follows_the_reading():
    df = pd.DataFrame({"country": list("abcdef"), "income_level": ["High", "Low"] * 3, "value": range(6)})
    assert group_column(df, item(restatement="Life expectancy by national income level.",
                                 need={"row": "country", "columns": ["country", "income level"]})) == "income_level"


def test_fill_window_never_reaches_past_today():
    entry = get_entry("fx-frankfurter")
    it = item(time={"asked": "", "chosen": "latest", "default_used": True, "end": "2030-01-01"})
    params = fill_window(entry, {}, it, TODAY)
    assert params["end"] == TODAY.isoformat() and params["start"] <= (TODAY - timedelta(days=10)).isoformat()


def test_totals_are_summed_in_python_over_the_window():
    df = pd.DataFrame({"date": ["2026-11-01", "2026-11-15", "2026-11-30", "2026-12-01"],
                       "precipitation_sum": [1.5, 2.25, 4.0, 9.0]})
    it = item(measure="rainfall", unit="mm", time={"asked": "last month", "chosen": "November 2026",
                                                   "default_used": False, "start": "2026-11-01", "end": "2026-11-30"})
    fact = quick.frame_fact(df, {"precipitation_sum": "mm"}, it, "precipitation_sum", "sum")
    assert fact["kind"] == "sum" and "7.75 mm" in fact["line"] and "3 date values" in fact["line"]


def test_a_region_name_narrows_the_table_instead_of_naming_a_row():
    df = pd.DataFrame({"country": ["A", "B", "C", "D", "E", "F"],
                       "region": ["North Land"] * 4 + ["South Land"] * 2, "value": [1.0, 5.0, 3.0, 2.0, 9.0, 8.0]})
    fact = quick.frame_fact(df, {}, item(measure="growth", comparison="rank", direction="highest",
                                         entities=[{"name": "North Land", "kind": "region", "status": "real"}]), "value")
    assert "B" in fact["line"] and "E" not in fact["line"].split("Next")[0]
    assert fact["scope"].startswith("Only rows where region")


def test_catalogue_clock_matches_validator_across_local_midnight(tmp_path, monkeypatch):
    """00:15 IST Dec 19 is still Dec 18 UTC; a default window must validate."""
    from datetime import datetime, timezone
    import sources

    class FixedUTC(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 18, 18, 45, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(sources, "datetime", FixedUTC)
    client = app(tmp_path, Scripted(fx_reading("quick fact"), FX_CHOICE), fx_http)
    r = client.post("/brain/interpret", json={"question": "yen per pound today?"}).json()
    s = client.post("/brain/source", json={"question": "yen per pound today?", "reading": r["reading"]}).json()
    assert s["route"] == "catalogue"
    assert s["catalogue"]["params"]["end"] == "2026-12-18"
    from sources.select import _dates
    assert _dates("exchange rates")[1] == TODAY
