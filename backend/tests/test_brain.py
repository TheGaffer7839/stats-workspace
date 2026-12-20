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
        if system.startswith("Decide what"):
            return json.dumps({"path":"external"})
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


def test_relationship_without_catalogue_match_reaches_web_evidence(tmp_path, monkeypatch):
    import brain.source as src

    question = "How does bus travel time compare with train travel time?"
    quote = "Bus travel time was twice the train travel time."
    llm = Scripted(
        reading(comparison="relationship", measure="travel time"),
        choice={"covers": "no"},
        point={"found": "passage", "passage": 0, "quote": quote},
    )
    llm.script["Select one matching catalogue"] = {"entry_id": "", "columns": []}

    def web(item, need, **kwargs):
        assert item.comparison == "relationship"
        return {"query": question, "tried": ["web"], "receipts": [], "candidates": [],
                "documents": [{"title": "Transit survey", "url": "https://example.org/transit",
                               "text": quote}]}

    monkeypatch.setattr(src, "web_candidates", web)
    client = app(tmp_path, llm)
    read = client.post("/brain/interpret", json={"question": question}).json()
    found = client.post("/brain/source", json={
        "question": question, "reading": read["reading"], "decision_id": read["decision_id"]
    }).json()
    assert "Select one matching catalogue" not in llm.calls
    assert "web" in found["tried"]
    answer = client.post("/brain/answer", json={"source_id": found["source_id"]}).json()
    assert answer["status"] == "answered" and answer["line"] == quote
    assert answer["source"]["name"] == "Transit survey"
    assert not answer.get("chart")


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


# ---------------------------------------------------------------------------
# Ops 029 / 031: no silent repair, no blocking on mild ambiguity, named vs inferred
# ---------------------------------------------------------------------------

from brain.interpret import mentioned  # noqa: E402
from brain.source import _clean_params  # noqa: E402
from brain.quick import period_of  # noqa: E402


def test_mild_ambiguity_answers_and_a_broken_word_stops():
    mild = validate(item(issues=[{"kind": "ambiguous", "message": "Read as mean annual temperature.",
                                  "options": ["Lowest recorded temperature"], "stop": False}]), "coldest place?", today=TODAY)
    assert blocking(mild) == []
    slip = validate(item(issues=[{"kind": "typo", "message": "An unknown abbreviation; which league?",
                                  "options": ["League A", "League B"], "stop": True}]), "best xyq team", today=TODAY)
    assert [i.kind for i in blocking(slip)] == ["typo"]


def test_inferred_things_are_not_named_and_never_filter():
    out = validate(item(entities=[{"name": "Somewhere Land", "kind": "country", "status": "real"},
                                  {"name": "United States", "kind": "country", "status": "real"}]),
                   "which country is coldest, and how does the us compare?", today=TODAY)
    named = {e.name: e.named for e in out.entities}
    assert named == {"Somewhere Land": False, "United States": True}
    assert mentioned("Norway", "populaton of norwy") and not mentioned("Norway", "coldest country")


def test_row_never_repeats_the_one_row_per_prefix():
    out = validate(item(need={"row": "one row per country", "columns": ["country", "temperature"]}), "q?", today=TODAY)
    assert out.need.row == "country"


def test_a_window_up_to_now_means_the_current_season():
    entry = get_entry("league-standings")
    it = item(time={"asked": "this season", "chosen": "season in progress", "default_used": False,
                    "start": "2026-10-01", "end": TODAY.isoformat()})
    params, _ = _clean_params(entry, {"league": "NHL", "season": 2025}, TODAY, it)
    assert params["season"] == 0
    past = item(time={"asked": "2015/16", "chosen": "2015-16 season", "default_used": False,
                      "start": "2015-08-01", "end": "2016-05-31"})
    params, _ = _clean_params(entry, {"league": "EPL", "season": 2015}, TODAY, past)
    assert params["season"] == 2015


def test_the_answer_states_the_season_and_cut_off():
    df = pd.DataFrame({"team": ["A", "B"], "season": [2026, 2026], "through": ["2026-12-16", "2026-12-17"],
                       "away_wins": [9, 12]})
    assert period_of(df) == "2026 season, games through 2026-12-17"
    fact = quick.frame_fact(df, {}, item(measure="away wins", comparison="rank", direction="highest"), "away_wins")
    assert fact["line"].endswith("(2026 season, games through 2026-12-17).")


def test_tables_must_hold_every_compared_thing_and_the_measure():
    rows = [["Country", "Top artist"], ["X", "Singer One"], ["Y", "Singer Two"], ["Z", "Singer One"]]
    need = {"columns": ["artist", "monthly listeners"], "measure": "monthly listeners", "row": "artist",
            "entities": ["Singer One", "Singer Three"], "comparison": "versus", "depth": "quick fact", "window": ""}
    assert score_table(rows, need)[0] == 0
    both = dict(need, entities=["Singer One", "Singer Two"])
    weak = score_table(rows, both)
    assert weak[0] == 0 and "no column for the measure" in weak[1][0]
    good = score_table([["Artist", "Monthly listeners"], ["Singer One", "90"], ["Singer Two", "80"]], both)
    assert good[0] > weak[0]


def test_blank_rank_header_is_named_from_its_cells():
    from brain.source import name_blank_headers
    rows = name_blank_headers([["", "Place", "Value"], ["1", "A", "3"], ["2", "B", "2"], ["3", "C", "1"]])
    assert rows[0] == ["Rank", "Place", "Value"]
    assert name_blank_headers([["", "Place"], ["x", "A"]])[0] == ["Column 1", "Place"]


def test_unit_cells_become_numbers_with_the_unit_in_the_header():
    out = tidy_numbers([["Place", "Temperature"], ["A", "30.40 °C (86.72 °F)"], ["B", "−1.5 °C (29.3 °F)"]])
    assert out == [["Place", "Temperature (°C)"], ["A", "30.40"], ["B", "-1.5"]]


def test_the_reader_is_told_which_seasons_are_in_progress():
    from brain.interpret import seasons_in_progress
    seasons = seasons_in_progress(TODAY)
    assert set(seasons) >= {"NBA", "NHL", "NFL", "MLB"}


def test_a_time_word_swapped_for_a_near_spelling_stops():
    out = validate(item(time={"asked": "this season", "chosen": "season in progress", "default_used": False,
                              "start": None, "end": None}), "best home record this second", today=TODAY)
    assert any(i.kind == "typo" and i.stop for i in blocking(out))
    fine = validate(item(time={"asked": "this season", "chosen": "season in progress", "default_used": False,
                               "start": None, "end": None}), "best home record this season", today=TODAY)
    assert blocking(fine) == []


def test_doubt_plus_a_guessed_scope_stops_but_doubt_alone_answers():
    doubt = [{"kind": "ambiguous", "message": "Unclear word; read as one meaning.", "options": ["one", "two"]}]
    guessed = validate(item(entities=[{"name": "Guessed Body", "kind": "organization", "status": "real"}],
                            issues=doubt), "best zzq team", today=TODAY)
    # Owner rule (ops 054/088): an ambiguity is answered with the default and stated, even with a guessed scope.
    assert blocking(guessed) == []
    assert blocking(validate(item(issues=doubt), "coldest place", today=TODAY)) == []


def test_python_ranks_a_found_table():
    from brain.routes import table_fact
    from api import parse
    cands = [{"title": "List", "url": "u", "rows": [["Rank", "Place", "Temperature (°C)"],
                                                    ["1", "Alpha", "30.4"], ["2", "Beta", "12.1"], ["3", "Gamma", "-5.3"]]}]
    found = table_fact(item(measure="average temperature", unit="°C", comparison="rank", direction="lowest",
                            need={"row": "place", "columns": ["place", "temperature"]}), cands, parse)
    assert found and "Gamma" in found[0]["line"] and "-5.3" in found[0]["line"]


def test_the_row_kind_is_not_a_named_thing():
    out = validate(item(entities=[{"name": "countries", "kind": "other", "status": "real"},
                                  {"name": "Alpha", "kind": "country", "status": "real"}],
                        need={"row": "country", "columns": ["country", "value"]}), "is alpha the hottest country?", today=TODAY)
    assert [e.name for e in out.entities] == ["Alpha"]


def test_python_ranks_a_raw_table_with_unit_cells():
    from brain.routes import table_fact
    from api import parse
    cands = [{"title": "List", "url": "u", "rows": [["", "Place", "Temperature"], ["1", "Alpha", "30.4 °C (86.7 °F)"],
                                                    ["2", "Beta", "12.1 °C (53.8 °F)"], ["3", "Gamma", "−5.3 °C (22.5 °F)"]]}]
    found = table_fact(item(measure="average temperature", comparison="rank", direction="highest",
                            need={"row": "place", "columns": ["place", "temperature"]}), cands, parse)
    assert found and "Alpha" in found[0]["line"] and "30.4" in found[0]["line"]


def test_a_plain_misspelled_time_word_answers_with_a_note():
    out = validate(item(time={"asked": "this season", "chosen": "season in progress", "default_used": False,
                              "start": None, "end": None}), "most wins this sesaon", today=TODAY)
    assert blocking(out) == [] and any(i.kind == "typo" and not i.stop for i in out.issues)


def test_the_thing_sought_is_not_a_named_thing():
    out = validate(item(entities=[{"name": "hottest place", "kind": "other", "status": "unknown"},
                                  {"name": "Place (unknown until lookup)", "kind": "other", "status": "unknown"},
                                  {"name": "Outer Belt places", "kind": "region", "status": "real"}],
                        need={"row": "place", "columns": ["place", "temperature"]}), "what's the hottest place?", today=TODAY)
    assert [(e.name, e.named) for e in out.entities] == [("Outer Belt places", False)]


def test_label_columns_skip_dash_and_code_cells():
    df = pd.DataFrame({"Team": ["Alpha x", "Beta x"], "GB": ["—", "2"], "W": [30, 28], "PCT": [0.75, 0.7]})
    assert quick.label_columns(df, ["W", "PCT"]) == ["Team"]


def test_python_skips_a_table_whose_columns_do_not_name_the_measure():
    from brain.routes import table_fact
    from api import parse
    cands = [{"title": "T", "url": "u", "rows": [["Team", "W", "L", "PCT"], ["A", "30", "10", "0.75"], ["B", "28", "12", "0.70"]]}]
    assert table_fact(item(measure="games won", comparison="rank", direction="highest",
                           need={"row": "team", "columns": ["team", "games won"]}), cands, parse) is None


def test_a_name_repeated_across_rows_is_not_a_row_to_compare():
    df = pd.DataFrame({"place": ["P1", "P2", "P3", "P4"], "top": ["Singer One", "Singer One", "Singer Two", "Singer One"],
                       "streams": [9.0, 5.0, 3.0, 2.0]})
    it = item(measure="streams", comparison="versus",
              entities=[{"name": "Singer One", "kind": "person", "status": "real"},
                        {"name": "Singer Two", "kind": "person", "status": "real"}])
    assert quick.frame_fact(df, {}, it, "streams") is None


def test_ranking_within_a_named_scope_even_when_it_is_small():
    df = pd.DataFrame({"name": ["T1", "T2", "T3", "T4"], "area": ["Northmark", "Southmark", "Northmark", "Eastmark"],
                       "height": [828.0, 541.0, 462.0, 400.0]})
    it = item(measure="height", comparison="rank", direction="highest",
              entities=[{"name": "Southmark", "kind": "region", "status": "real"}])
    assert quick.frame_fact(df, {}, it, "height")["line"].startswith("Highest height: T2")


def test_two_named_things_ranked_become_a_comparison():
    out = validate(item(comparison="rank", entities=[{"name": "Alpha", "kind": "person", "status": "real"},
                                                     {"name": "Beta", "kind": "person", "status": "real"}]),
                   "is alpha bigger than beta?", today=TODAY)
    assert out.comparison == "versus"


def test_bracketed_second_figures_keep_the_first_number():
    out = tidy_numbers([["River", "Length (km)"], ["A", "6,650(7,088)"], ["B", "6,275"], ["C", "5,539"],
                        ["D", "5,410"], ["E", "5,100"]])
    assert [r[1] for r in out[1:]] == ["6650", "6275", "5539", "5410", "5100"]


def test_wikipedia_answers_are_reused_and_busy_replies_retried(monkeypatch):
    import brain.source as src
    monkeypatch.setattr(src.time, "sleep", lambda s: None)
    src._WIKI_CACHE.clear()
    calls = []

    def http(url):
        calls.append(url)
        return (429, None) if len(calls) == 1 else (200, {"ok": 1})
    assert src._patient(http, "u1") == (200, {"ok": 1}) and len(calls) == 2
    assert src._patient(http, "u1") == (200, {"ok": 1}) and len(calls) == 2


def test_a_league_inside_the_row_phrase_stays_named_and_the_measure_is_no_chip():
    out = validate(item(entities=[{"name": "Northern League", "kind": "organization", "status": "real"},
                                  {"name": "Goal tally", "kind": "other", "status": "real"}],
                        measure="goal tally", need={"row": "Northern League club", "columns": ["club", "goals"]}),
                   "which northern league club had the best goal tally?", today=TODAY)
    assert [e.name for e in out.entities] == ["Northern League"]


def test_rank_columns_are_not_offered_as_a_measure_to_relate():
    df = pd.DataFrame({"Rank": [1, 2, 3], "place": ["A", "B", "C"], "value": [3.0, 2.0, 1.0]})
    fact = quick.frame_fact(df, {}, item(measure="value", comparison="rank", direction="highest"), "value")
    assert not any("Rank" in o["question"] for o in quick.offers(item(measure="value"), df, "value", fact, has_time=False))


def test_footnote_marks_after_numbers_are_dropped():
    out = tidy_numbers([["River", "Length"], ["A", "3,180*(2,900)"], ["B", "2,888*"], ["C", "2,809"], ["D", "2,740"], ["E", "2,615†"]])
    assert [r[1] for r in out[1:]] == ["3180", "2888", "2809", "2740", "2615"]


def test_after_a_correction_rule_guards_note_instead_of_stopping():
    out = validate(item(time={"asked": "this season", "chosen": "season in progress", "default_used": False,
                              "start": None, "end": None}), "best home record this second", today=TODAY, corrected=True)
    assert blocking(out) == [] and any(i.kind == "typo" for i in out.issues)


def test_member_rows_roll_up_to_the_asked_groups():
    df = pd.DataFrame({"player": ["P1", "P2", "P3", "P4"], "team": ["Club A", "Club A", "Club B", "Club B"],
                       "league": ["L"] * 4, "goals": [25.0, 10.0, 24.0, 20.0]})
    fact = quick.frame_fact(df, {}, item(measure="goals scored", comparison="rank", direction="highest"),
                            "goals", "sum", "team")
    assert fact["line"].startswith("Highest goals scored: Club B") and "44" in fact["line"]
    assert "per team" in fact["scope"]


def test_a_table_must_mention_a_year_the_question_names():
    rows = [["Club", "Goals"], ["A", "71"], ["B", "68"]]
    need = {"columns": ["club", "goals"], "measure": "goals", "row": "club", "entities": [], "comparison": "rank",
            "depth": "quick fact", "window": "2015/16 season", "asked_time": "2015/16"}
    assert score_table(rows, need, "All-time scorers")[0] == 0
    assert score_table(rows, need, "2015–16 league season")[0] > 0


def test_rows_finer_than_the_asked_row_do_not_fit():
    rows = [["Player", "Club", "Goals"], ["P1", "Club A", "25"], ["P2", "Club B", "24"], ["P3", "Club A", "20"]]
    need = {"columns": ["club", "goals"], "measure": "goals", "row": "club", "entities": [], "comparison": "rank",
            "depth": "quick fact", "window": ""}
    assert score_table(rows, need)[0] == 0
    clubs = [["Club", "Goals"], ["Club A", "71"], ["Club B", "68"], ["Club C", "60"]]
    assert score_table(clubs, need)[0] > 0


def test_row_head_is_the_head_noun():
    from brain.interpret import row_head
    assert row_head("river (A, B)") == "river"
    assert row_head("Northern League clubs, by goals") == "club"
    assert row_head("country") == "country"


def test_answer_first_handoff_retains_deeper_table(tmp_path):
    client = app(tmp_path, Scripted(fx_reading("analysis"), FX_CHOICE), fx_http)
    question = "Track GBP versus JPY"
    read = client.post("/brain/interpret", json={"question":question}).json()
    payload = {"question":question, "decision_id":read["decision_id"], "reading": read["reading"]}
    assert client.post("/brain/source", json={**payload, "question":"unrelated"}).status_code == 422
    found = client.post("/brain/source", json=payload).json()
    result = client.post("/brain/answer", json={"source_id":found["source_id"]}).json()
    assert result["status"] == "answered"
    assert result["line"] and result["offers"]
    assert result["next"]["kind"] == "catalogue"


def test_evaluator_uses_decision_for_both_paths(tmp_path):
    from brain.eval import run_one

    class Direct:
        def complete(self, messages, max_tokens=None):
            assert messages[0]["content"].startswith("Decide what")
            return json.dumps({"path":"compute", "steps":[{"op":"add","a":"4","b":"6","label":"sum"}],
                               "answer":"{s1}"})

    q = {"id":"direct", "question":"4 plus 6", "area":"_generic", "depth":"quick fact", "flag":"none"}
    result = run_one(app(tmp_path, Direct()), q, None)
    assert result["route"] == "compute" and result["answer"]["line"] == "10"
    q.update(question="Track GBP versus JPY", depth="analysis")
    result = run_one(app(tmp_path, Scripted(fx_reading("analysis"), FX_CHOICE), fx_http), q, None)
    assert result["route"] == "catalogue" and result["answer"]["status"] == "answered"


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

def test_chart_failure_never_changes_a_completed_calculation(tmp_path, monkeypatch):
    from brain import charts

    calls = []

    class Calculator:
        def complete(self, messages, max_tokens=None):
            assert messages[0]["content"].startswith("Decide what")
            calls.append("calculate")
            return json.dumps({"path": "compute", "steps": [
                {"op":"add","a":"42","b":"58","label":"Total"}], "answer":"{s1}%"})

    def broken(*args, **kwargs):
        calls.append("chart")
        raise RuntimeError("chart unavailable")

    monkeypatch.setattr(charts, "from_evidence", broken)
    question = "What is the total of these shares? A 42%, B 58%"
    answer = app(tmp_path, Calculator()).post("/brain/interpret", json={"question":question}).json()["answer"]
    assert calls == ["calculate", "chart"]
    assert answer["kind"] == "compute" and answer["line"] == "100%"
    assert answer["table"]["rows"] and "chart" not in answer


def test_optional_chart_rejects_unserializable_values(monkeypatch):
    from brain import charts
    from brain.routes import with_chart

    answer = {"status":"answered", "line":"verified", "kind":"estimate", "table":{"rows":[[2]]}}
    monkeypatch.setattr(charts, "from_evidence", lambda *a, **kw: {"value":float("nan")})
    assert with_chart(answer, "input") is answer


def test_lookup_does_not_take_a_maximum_from_an_unrelated_web_table():
    from brain.routes import table_fact

    rows = [["District","Income"], ["North","50"], ["South","80"]]
    frame = pd.DataFrame({"District":["North","South"], "Income":[50,80]})
    it = item(measure="Income", comparison="lookup")
    assert table_fact(it, [{"rows":rows}], lambda _: frame) is None
    ranking = it.model_copy(update={"comparison":"rank"})
    assert table_fact(ranking, [{"rows":rows}], lambda _: frame)[0]["value"] == 80


def test_model_cannot_select_pinned_season_by_default(tmp_path):
    choice = {"entry_id":"football-pl-2015-16", "covers":"fully"}
    llm = Scripted(reading(measure="pass share"), choice)
    client = app(tmp_path, llm)
    for when in ("this season", "in 2015", "in 2015/16"):
        question = "Does pass share predict Premier League wins " + when + "?"
        out = client.post("/catalogue/suggest", json={"question":question}).json()["proposal"]
        assert out["entry_id"] == ("football-pl-2015-16" if when == "in 2015/16" else None)


def test_club_goal_ranking_uses_both_venues_and_no_player_table(tmp_path, monkeypatch):
    from sources import sports

    def results(http, league, year):
        assert league == "EPL" and year == sports.current("EPL")
        return [("2025-01-01","Red","Green",2,1,False),
                ("2025-01-02","Green","Red",2,3,False)]

    monkeypatch.setattr(sports, "game_rows", results)
    llm = Scripted(reading(comparison="rank", direction="highest", measure="goals scored"),
                   {"entry_id":"football-players", "covers":"fully"})
    client = app(tmp_path, llm)
    question = "Which team has the most goals in the EPL this season?"
    read = client.post("/brain/interpret", json={"question":question}).json()
    found = client.post("/brain/source", json={"question":question, "reading":read["reading"],
                                               "decision_id":read["decision_id"]}).json()
    assert found["catalogue"]["entry_id"] == "league-standings"
    answer = client.post("/brain/answer", json={"source_id":found["source_id"]}).json()
    assert "Red" in answer["line"] and answer["chart"]["value"] == "5"
    assert answer["chart"]["table"]["rows"] == [["Red",5],["Green",3]]

def test_web_comparison_reads_distinct_rows_not_one_cell_for_both():
    item = Interpretation.model_validate(reading(
        comparison="versus", measure="annual price",
        entities=[{"name": "JioHotstar Super", "kind": "product", "status": "real"},
                  {"name": "Amazon Prime", "kind": "product", "status": "real"},
                  {"name": "India", "kind": "country", "status": "real"}]))
    question = "Compare JioHotstar Super and Amazon Prime in India"
    cand = {"title": "Plans", "url": "https://example.org/plans",
            "rows": [["Plan", "Published price"],
                     ["JioHotstar Super", "₹149 per month or ₹1,099 per year"],
                     ["Amazon Prime", "₹1,499 per year"]]}
    llm = Scripted(point={"found": "table", "candidate": 0, "row": 1,
                          "column": "Published price", "sentence": "Both cost {value}."})
    fact = quick.web_fact(llm, item, question, [cand], [])
    assert fact["line"] == ("Published price: JioHotstar Super — ₹149 per month or ₹1,099 per year; "
                            "Amazon Prime — ₹1,499 per year.")
    assert fact["candidate"] == 0 and fact["evidence"] == fact["line"]
    assert quick.web_fact(llm, item, question, [{**cand, "rows": cand["rows"][:2]}], []) is None
    duplicate = {**cand, "rows": cand["rows"] + [["Amazon Prime", "₹2,000 per year"]]}
    assert quick.web_fact(llm, item, question, [duplicate], []) is None
    missing = {**cand, "rows": [cand["rows"][0], cand["rows"][1], ["Amazon Prime", ""]]}
    assert quick.web_fact(llm, item, question, [missing], []) is None


def test_web_comparison_requires_all_subjects_and_verbatim_passage():
    item = Interpretation.model_validate(reading(
        comparison="versus", entities=[{"name": "Alpha", "kind": "product", "status": "real"},
                                       {"name": "Beta", "kind": "product", "status": "real"},
                                       {"name": "Gamma", "kind": "product", "status": "real"}]))
    cand = {"title": "T", "url": "https://example.org", "rows": [
        ["Item", "Price"], ["Alpha", "$10"], ["Beta", "$20"]]}
    llm = Scripted(point={"found": "table", "candidate": 0, "row": 1, "column": "Price",
                          "sentence": "All cost {value}."})
    assert quick.web_fact(llm, item, "Compare Alpha, Beta and Gamma", [cand], []) is None
    quote = "Alpha costs $10 and Beta costs $20; Gamma costs $30."
    docs = [{"title": "T", "url": "https://example.org", "text": quote}]
    llm = Scripted(point={"found": "passage", "passage": 0, "quote": quote, "sentence": "All cost {value}."})
    assert quick.web_fact(llm, item, "Compare Alpha, Beta and Gamma", [], docs)["line"] == quote
    llm = Scripted(point={"found": "passage", "passage": 0, "quote": "Alpha costs $10", "sentence": "All cost {value}."})
    assert quick.web_fact(llm, item, "Compare Alpha, Beta and Gamma", [], docs) is None


def test_numeric_versus_does_not_return_a_single_matched_subject():
    item = Interpretation.model_validate(reading(
        comparison="versus", entities=[{"name": "Alpha", "kind": "product", "status": "real"},
                                       {"name": "Beta", "kind": "product", "status": "real"}]))
    frame = pd.DataFrame({"Item": ["Alpha", "Other"], "Price": [10, 20]})
    assert quick.frame_fact(frame, {}, item, "Price") is None

def test_numeric_versus_requires_all_distinct_subjects():
    entities = [{"name": name, "kind": "product", "status": "real"} for name in ("Alpha", "Beta", "Gamma")]
    item = Interpretation.model_validate(reading(comparison="versus", entities=entities))
    frame = pd.DataFrame({"Item": ["Alpha", "Beta", "Other"], "Price": [10, 20, 30]})
    assert quick.frame_fact(frame, {}, item, "Price") is None
    item = Interpretation.model_validate(reading(comparison="versus", entities=entities[:2]))
    fact = quick.frame_fact(frame, {}, item, "Price")
    assert fact["kind"] == "versus" and "Alpha" in fact["line"] and "Beta" in fact["line"]
    aliases = [{"name": name, "kind": "product", "status": "real"} for name in ("Alpha", "Alpha Plan")]
    item = Interpretation.model_validate(reading(comparison="versus", entities=aliases))
    frame = pd.DataFrame({"Item": ["Alpha Plan", "Other"], "Price": [10, 20]})
    assert quick.frame_fact(frame, {}, item, "Price") is None

def test_reader_comparison_requires_each_subject_and_preserves_separate_values(monkeypatch):
    from brain import reader
    item = Interpretation.model_validate(reading(
        measure="price", comparison="versus", entities=[{"name": "Alpha", "kind": "product", "status": "real"},
                                       {"name": "Beta", "kind": "product", "status": "real"}]))
    docs = [{"text": "Alpha costs 10 dollars.", "title": "Alpha", "url": "https://example.org/a"},
            {"text": "Beta costs 20 dollars.", "title": "Beta", "url": "https://example.org/b"}]
    rows = reader.verify([reader.Row(item="Alpha", value="10", unit="dollars", quote=docs[0]["text"], page=0),
                          reader.Row(item="Beta", value="20", unit="dollars", quote=docs[1]["text"], page=1)], docs)
    assert len(rows) == 2
    monkeypatch.setattr(reader, "retrieve", lambda *a: (docs, ["Monid"]))
    monkeypatch.setattr(reader, "read", lambda *a: rows[:1])
    partial = reader.answer(None, "Compare Alpha and Beta", item, None)
    assert partial["status"] == "answered"          # what was verified is shown...
    assert "Not found: Beta" in partial["line"]      # ...and the missing side is named, never invented
    assert [f["found"] for f in partial["facts"]] == [True, False]
    monkeypatch.setattr(reader, "read", lambda *a: rows)
    # A plain sentence is used only when every number in it comes from the grounded rows.
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Say(line="Beta costs more: 20 dollars against 10 dollars."))
    result = reader.answer(None, "Compare Alpha and Beta", item, None)
    assert result["status"] == "answered"
    assert result["line"] == "Beta costs more: 20 dollars against 10 dollars."
    assert [q["quote"] for q in result["quotes"]] == ["Alpha costs 10 dollars.", "Beta costs 20 dollars."]
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Say(line="Beta costs 25 dollars."))
    assert reader.answer(None, "Compare Alpha and Beta", item, None)["line"] == "“Alpha costs 10 dollars.” “Beta costs 20 dollars.”"
    def unavailable(*a):
        raise reader.ProviderError("offline")
    monkeypatch.setattr(reader, "structured", unavailable)
    result = reader.answer(None, "Compare Alpha and Beta", item, None)
    assert result["line"] == "“Alpha costs 10 dollars.” “Beta costs 20 dollars.”"
    qualified = [{**rows[0], "quote": "Alpha Family costs 10 dollars."}, rows[1]]
    monkeypatch.setattr(reader, "read", lambda *a: qualified)
    qualified_result = reader.answer(None, "Compare Alpha and Beta", item, None)
    assert "Alpha Family costs 10 dollars." in qualified_result["line"]
    assert qualified_result["table"]["columns"] == ["quote", "source"]
    assert qualified_result["table"]["rows"][0][0] == "Alpha Family costs 10 dollars."
    # A repeated value for one subject is the same evidence, not an ambiguity.
    monkeypatch.setattr(reader, "read", lambda *a: rows + [rows[0]])
    assert reader.answer(None, "Compare Alpha and Beta", item, None)["status"] == "answered"
    # A quote naming both subjects grounds neither: Alpha's value is not used, and Alpha is reported missing.
    mixed = [{**rows[0], "quote": "Alpha costs 10 dollars and Beta costs 20 dollars."}, rows[1]]
    monkeypatch.setattr(reader, "read", lambda *a: mixed)
    result = reader.answer(None, "Compare Alpha and Beta", item, None)
    assert [f["thing"] for f in result["facts"] if not f["found"]] == ["Alpha"]
    assert "Not found: Alpha" in result["line"]

def test_partial_reader_defers_to_grounded_comparison_table(tmp_path, monkeypatch):
    import brain.source as src
    from brain import reader
    question = "Compare Alpha and Beta prices"
    readout = reading(restatement=question, comparison="versus", measure="price",
                      entities=[{"name": "Alpha", "kind": "product", "status": "real"},
                                {"name": "Beta", "kind": "product", "status": "real"}],
                      need={"row": "product", "columns": ["item", "price"]})
    llm = Scripted(readout, choice={"covers": "no"},
                   point={"found": "table", "candidate": 0, "row": 1, "column": "Price",
                          "sentence": "Both cost {value}."})
    llm.script["Select one matching catalogue"] = {"entry_id": "", "columns": []}
    cand = {"title": "Prices", "url": "https://example.org/prices", "table": "1", "score": 3, "reasons": [],
            "rows": [["Item", "Price"], ["Alpha", "$10/year"], ["Beta", "$20/year"]]}
    monkeypatch.setattr(src, "web_candidates", lambda *a, **k: {
        "query": question, "tried": ["web"], "receipts": [], "candidates": [cand], "documents": []})
    attempts = []
    def attempt(*args, **kwargs):
        attempts.append(kwargs.get("prefetched"))
        return {"status": "missing", "tried": ["reader"]}
    monkeypatch.setattr(reader, "answer", attempt)
    client = app(tmp_path, llm)
    read = client.post("/brain/interpret", json={"question": question}).json()
    found = client.post("/brain/source", json={"question": question, "reading": read["reading"],
                                                "decision_id": read["decision_id"]}).json()
    assert "source_id" in found, found
    answer = client.post("/brain/answer", json={"source_id": found["source_id"]}).json()
    assert answer["status"] == "answered"
    assert answer["line"] == "Price: Alpha — $10/year; Beta — $20/year."
    assert len(attempts) == 1 and attempts[0]["candidates"] == [cand]
    # Re-answering the stored source is an independent request, not a stale
    # outcome from another invocation of the reader.
    again = client.post("/brain/answer", json={"source_id": found["source_id"]}).json()
    assert again["line"] == answer["line"]
    assert len(attempts) == 2

def test_comparison_ignores_only_redundant_inferred_parent():
    from brain import quick
    item = Interpretation.model_validate(reading(
        comparison="versus", entities=[{"name": "Alpha Family", "kind": "product", "status": "real"},
                                        {"name": "Alpha", "kind": "product", "status": "real"},
                                        {"name": "Beta", "kind": "product", "status": "real"},
                                        {"name": "India", "kind": "country", "status": "real"}]))
    question = "Compare Alpha Family and Beta in India"
    assert [e.name for e in quick._comparison_entities(item, question)] == ["Alpha Family", "Beta"]
    cand = {"title": "Prices", "url": "https://example.org", "rows": [
        ["Item", "Price"], ["Alpha Family", "$10"], ["Beta", "$20"]]}
    fact = quick._table_comparison(item, question, cand, "Price")
    assert fact and fact["value"] == "$10; $20"
    assert "Alpha Family" in fact["line"] and "Beta" in fact["line"]
    explicit = "Compare Alpha, Alpha Family, and Beta in India"
    assert [e.name for e in quick._comparison_entities(item, explicit)] == ["Alpha Family", "Alpha", "Beta"]
    assert quick._table_comparison(item, explicit, cand, "Price") is None


def test_reader_reuses_verified_comparison_documents_and_receipts(monkeypatch):
    from brain import reader
    item = Interpretation.model_validate(reading(
        measure="price", comparison="versus", entities=[{"name": "Alpha", "kind": "product", "status": "real"},
                                       {"name": "Beta", "kind": "product", "status": "real"}]))
    docs = [{"text": "Alpha costs 10 dollars.", "title": "Alpha", "url": "https://example.org/a"},
            {"text": "Beta costs 20 dollars.", "title": "Beta", "url": "https://example.org/b"}]
    verified = reader.verify([reader.Row(item="Alpha", value="10", quote=docs[0]["text"], page=0),
                              reader.Row(item="Beta", value="20", quote=docs[1]["text"], page=1)], docs)
    monkeypatch.setattr(reader, "read", lambda *a: verified)
    monkeypatch.setattr(reader, "retrieve", lambda *a: pytest.fail("already have sufficient evidence"))
    receipt = {"run_id": "original-search"}
    result = reader.answer(None, "Compare Alpha and Beta", item, None,
                           prefetched={"documents": docs, "receipts": [receipt]})
    assert result["line"] == "“Alpha costs 10 dollars.” “Beta costs 20 dollars.”"
    assert result["receipts"] == [receipt]

    # Partial evidence must still attempt fresh research, never manufacture the other subject.
    calls = []
    monkeypatch.setattr(reader, "read", lambda *a: verified[:1])
    monkeypatch.setattr(reader, "retrieve", lambda *a: (calls.append(True) or docs, ["search"]))
    result = reader.answer(None, "Compare Alpha and Beta", item, None,
                           prefetched={"documents": docs})
    assert calls == [True]
    assert "Not found: Beta" in result["line"]
    assert [f["found"] for f in result["facts"]] == [True, False]


def test_reader_comparison_accepts_fact_box_values_on_each_subjects_own_page(monkeypatch):
    from brain import reader
    item = Interpretation.model_validate(reading(
        measure="length", comparison="versus", entities=[{"name": "Alpha River", "kind": "other", "status": "real"},
                                       {"name": "Beta River", "kind": "other", "status": "real"}]))
    docs = [{"text": "Length | 3,766 km", "title": "Alpha River", "url": "https://en.wikipedia.org/wiki/Alpha_River"},
            {"text": "Length | 6,300 km", "title": "Beta", "url": "https://en.wikipedia.org/wiki/Beta"},
            {"text": "The Gamma list says 9,999 km.", "title": "List of rivers", "url": "https://en.wikipedia.org/wiki/List"}]
    rows = reader.verify([reader.Row(item="Alpha River", value="3,766", unit="km", quote="Length | 3,766 km", page=0),
                          reader.Row(item="Beta River", value="6,300", unit="km", quote="Length | 6,300 km", page=1),
                          reader.Row(item="Beta River", value="9,999", unit="km", quote="The Gamma list says 9,999 km.", page=2)], docs)
    monkeypatch.setattr(reader, "retrieve", lambda *a: (docs, ["Wikipedia"]))
    monkeypatch.setattr(reader, "read", lambda *a: rows)
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Say(line="Beta River is longer: 6,300 km against 3,766 km."))
    result = reader.answer(None, "Which is longer, Alpha River or Beta River?", item, None)
    assert result["status"] == "answered"
    assert result["line"] == "Beta River is longer: 6,300 km against 3,766 km."
    # A value on another page that does not name the subject is not grounded to it.
    assert "9,999" not in " ".join(q["quote"] for q in result["quotes"])


def test_percentages_and_rates_are_never_summed_across_rows():
    df = pd.DataFrame({"club": ["A", "B", "C"], "region": ["North", "North", "South"],
                       "win_pct": [45.0, 50.0, 40.0], "points": [21.5, 18.0, 15.5], "goals": [12, 9, 7]})
    pct_item = item(measure="win percentage", unit="percent")
    assert quick.frame_fact(df, {"win_pct": "percent"}, pct_item, "win_pct", "sum") is None
    assert quick.frame_fact(df, {"win_pct": "percent"}, pct_item, "win_pct", "sum", group="region") is None
    assert quick.frame_fact(df, {"points": "per game"}, item(measure="points per game"), "points", "sum") is None
    # Additive counts still sum cleanly, and cross-sectional percentage means are labelled unweighted.
    assert quick.frame_fact(df, {"goals": "count"}, item(measure="goals"), "goals", "sum")["value"] == 28.0
    mean_fact = quick.frame_fact(df, {"win_pct": "percent"}, pct_item, "win_pct", "mean")
    assert mean_fact and mean_fact["value"] == 45.0 and "unweighted average" in mean_fact["line"]


def test_raw_count_column_cannot_answer_rate_or_percent_question():
    df = pd.DataFrame({"person": ["P1", "P2", "P3"], "attempts": [120, 150, 118], "points": [18.4, 22.1, 14.5]})
    rate_ask = item(measure="attempts per game", unit="per game")
    assert quick.frame_fact(df, {"attempts": "count"}, rate_ask, "attempts", "mean") is None
    assert quick.frame_fact(df, {"attempts": "count"}, rate_ask, "attempts", "value") is None
    pct_ask = item(measure="share", unit="percent")
    assert quick.frame_fact(df, {"attempts": "count"}, pct_ask, "attempts", "value") is None
    # A genuine per-game column still answers a per-game question.
    ok = quick.frame_fact(df, {"points": "per game"}, item(measure="points per game", comparison="rank", direction="highest"), "points", "value")
    assert ok and "P2" in ok["line"]


def test_single_period_table_does_not_fabricate_over_time_aggregate_or_rank():
    df = pd.DataFrame({"club": ["A", "B", "C"], "season": [2026, 2026, 2026], "win_pct": [45.0, 50.0, 40.0]})
    trend_ask = item(measure="win percentage", comparison="over time")
    assert quick.frame_fact(df, {"win_pct": "percent"}, trend_ask, "win_pct", "mean") is None
    assert quick.frame_fact(df, {"win_pct": "percent"}, trend_ask, "win_pct", "value") is None
    # A multi-entity panel across seasons also cannot be collapsed to one scalar for an over-time question.
    panel = pd.DataFrame({"person": ["P1", "P2", "P1", "P2"], "season": [2025, 2025, 2026, 2026],
                          "attempts": [100, 140, 120, 160]})
    assert quick.frame_fact(panel, {"attempts": "count"}, item(measure="attempts", comparison="over time"),
                            "attempts", "mean") is None
    # Single-series multi-year data still produces a valid average.
    multi = pd.DataFrame({"year": [2024, 2025, 2026], "win_pct": [48.0, 45.0, 42.0]})
    ok = quick.frame_fact(multi, {"win_pct": "percent"}, trend_ask, "win_pct", "mean")
    assert ok and ok["value"] == 45.0


def test_row_count_does_not_answer_rate_share_or_trend_questions():
    df = pd.DataFrame({"host": ["Club A", "Club B", "Club C"], "visitor": ["Club D", "Club E", "Club F"],
                       "season": [2026, 2026, 2026], "score": [2, 1, 3]})
    assert quick.frame_fact(df, {}, item(measure="home win rate", unit="percent"), None, "count") is None
    assert quick.frame_fact(df, {}, item(measure="share of matches won", comparison="share"), None, "count") is None
    assert quick.frame_fact(df, {}, item(measure="matches", comparison="over time"), None, "count") is None
    assert quick.frame_fact(df, {}, item(measure="average score"), None, "count") is None
    # Genuine row-count lookups still succeed.
    ok = quick.frame_fact(df, {}, item(measure="matches", comparison="lookup"), None, "count")
    assert ok and ok["kind"] == "count" and ok["value"] == 3


def test_compare_offer_does_not_treat_abstract_topic_as_table_row():
    df = pd.DataFrame({"club": ["Alpha", "Beta", "Gamma", "Delta"], "score": [10, 20, 30, 40]})
    it = item(measure="score", comparison="rank", direction="highest",
              entities=[{"name": "Abstract concept", "kind": "other", "status": "real"}])
    fact = quick.frame_fact(df, {}, it, "score", "value")
    compare = [o for o in quick.offers(it, df, "score", fact) if o["kind"] == "compare"]
    assert compare and "Abstract concept" not in compare[0]["question"] and "Delta" in compare[0]["question"]


def test_empirical_claims_never_shortcut_to_generic_fact_explanations():
    from brain import decision
    from brain.routes import Ask
    class FactLLM:
        def complete(self, messages, max_tokens=None):
            return json.dumps({"path": "fact", "answer": "General textbook explanation without numbers.",
                               "reference": "General Encyclopedia", "deeper": ["a", "b", "c", "d"], "proxy": None})
    plan, answer = decision.decide(FactLLM(), Ask(question="Regional rainfall is rising faster than before."))
    assert plan.path == "external" and answer is None
    # Pure definitional questions may still use the fast qualitative fact path.
    plan2, answer2 = decision.decide(FactLLM(), Ask(question="What is compound interest?"))
    assert plan2.path == "fact" and answer2 and answer2["status"] == "answered"


def test_decision_provider_error_falls_through_to_interpret_without_leaking_schema_errors(tmp_path):
    class FailingDecide(Scripted):
        def complete(self, messages, max_tokens=None):
            if messages[0]["content"].startswith("Decide what"):
                raise ProviderError("Provider failed JSON schema validation twice.")
            return super().complete(messages, max_tokens)
    client = app(tmp_path, FailingDecide(fx_reading("quick fact")))
    resp = client.post("/brain/interpret", json={"question": "yen per pound today?"})
    assert resp.status_code == 200 and resp.json()["reading"]["depth"] == "quick fact"
    # Even if interpret itself fails, raw schema validation details are never leaked to the user.
    broken = app(tmp_path, Scripted(None))
    err = broken.post("/brain/interpret", json={"question": "yen per pound today?"})
    assert err.status_code == 503 and "schema" not in err.json()["detail"].lower()


def test_a_correction_is_not_reused_for_the_next_person(monkeypatch):
    from types import SimpleNamespace
    from brain import routes
    calls = []

    def reading(client, question, previous=None, correction=None):
        calls.append(correction)
        return SimpleNamespace(depth="quick fact", said=correction or "as asked")
    monkeypatch.setattr(routes, "interpret", reading)
    q = "a question only this test asks"
    routes.read(None, q, correction="Ghana")
    assert routes.cached_reading(q).said == "Ghana"
    assert routes.read(None, q).said == "as asked"
    assert routes.read(None, q).said == "as asked" and calls == ["Ghana", None]
