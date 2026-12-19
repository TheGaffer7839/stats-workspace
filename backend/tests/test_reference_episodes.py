"""Fixed-host episode count routes use the complete, validated source lists."""
from datetime import date
from urllib.parse import unquote, urlsplit

import pytest
from brain import reference
from brain.interpret import Interpretation
from test_brain import app, reading, Scripted

TODAY = date(2026, 12, 19)
QUESTION = "Which has more episodes, Alpha or Beta?"


def reading_data(**over):
    return reading(**({"restatement": "Compare the total number of episodes of Alpha and Beta.",
                       "category": "film-tv", "comparison": "versus", "measure": "total number of episodes",
                       "shape": "entities with attributes", "need": {"row": "TV series", "columns": ["title", "total episodes"]},
                       "entities": [{"name": name, "kind": "work", "status": "real"} for name in ("Alpha", "Beta")]} | over))


def provider(variant=None):
    def get(url):
        parsed = urlsplit(url)
        assert parsed.netloc == "api.tvmaze.com"
        if parsed.path == "/search/shows":
            name = unquote(parsed.query[2:])
            sid = {"Alpha": 1, "Beta": 2}[name]
            show = {"id": sid, "name": name, "status": "Ended"}
            if variant == "ongoing":
                show["status"] = "Running"
            if variant == "ambiguous":
                return 200, [{"show": show}, {"show": {**show, "id": sid + 100}}]
            if variant == "fuzzy":
                show["name"] += " 2"
            return 200, [{"show": show}]
        sid = int(parsed.path.split("/")[2])
        eps = [{"id": 100 * sid + n, "season": 1, "number": n, "type": "regular", "airdate": "2020-01-01"}
               for n in range(1, 4 + sid)]
        if variant == "duplicate":
            eps.append(dict(eps[0]))
        elif variant == "special":
            eps[0]["type"] = "significant_special"
        elif variant == "future":
            eps[0]["airdate"] = "2028-01-01"
        elif variant == "missing":
            eps[0].pop("airdate")
        elif variant == "unavailable":
            return 503, None
        return 200, eps
    return get


@pytest.mark.parametrize("measure", ["total number of episodes", "total number of episodes of the series",
                                     "total episode count of the television shows"])
def test_episode_route_counts_and_charts_actual_rows(tmp_path, measure):
    llm = Scripted(reading_data(measure=measure))
    client = app(tmp_path, llm, http=provider())
    read = client.post("/brain/interpret", json={"question": QUESTION}).json()
    result = client.post("/brain/source", json={"question": QUESTION, "reading": read["reading"],
                                               "decision_id": read["decision_id"]}).json()
    assert result["route"] == "reference", result
    answer = client.post("/brain/answer", json={"source_id": result["source_id"]}).json()
    assert answer["status"] == "answered"
    assert answer["table"]["rows"] == [["Alpha", 4], ["Beta", 5]]
    assert "Beta has 1 more than Alpha" in answer["line"]
    assert answer["source"]["url"].endswith("/1/episodes")
    assert answer["references"][0]["url"].endswith("/2/episodes")
    assert answer["chart"]["kind"] == "pair"
    assert llm.calls == ["You read questions"]


@pytest.mark.parametrize("variant", ["duplicate", "special", "future", "missing", "unavailable", "ongoing", "ambiguous", "fuzzy"])
def test_incomplete_or_ambiguous_source_does_not_answer(variant):
    item = Interpretation.model_validate(reading_data())
    assert reference.episode_answer(QUESTION, item, provider(variant), TODAY) is None


@pytest.mark.parametrize("question", ["Which has more episodes in season 1, Alpha or Beta?", "Which has more episodes including specials, Alpha or Beta?", "Which has more episodes, Alpha or Gamma?", "Which has more episodes since 2020, Alpha or Beta?"])
def test_scoped_or_mismatched_questions_do_not_fetch(question):
    item = Interpretation.model_validate(reading_data())
    assert reference.episode_answer(question, item, lambda _: pytest.fail("wrong route"), TODAY) is None


def test_reference_deadline_returns_to_research(monkeypatch):
    item = Interpretation.model_validate(reading_data())
    monkeypatch.setattr(reference, "wait", lambda jobs, timeout: (set(), set(jobs)))
    assert reference.episode_answer(QUESTION, item, provider(), TODAY) is None

@pytest.mark.parametrize("measure", ["number of seasons", "number of episodes per season", "number of missing episodes",
                                     "total number of specials", "total runtime of episodes"])
def test_reference_rejects_measure_changes(measure):
    item = Interpretation.model_validate(reading_data(measure=measure))
    assert reference.episode_answer(QUESTION, item, lambda _: pytest.fail("wrong metric"), TODAY) is None


@pytest.mark.parametrize("params", [{"entity": "Q1", "properties": "P1"},
                                    {"entity": "Q1", "properties": "P1", "scope": "entity"}])
def test_single_wikidata_subject_cannot_cover_comparison(params):
    from brain.source import choose_catalogue, need
    item = Interpretation.model_validate(reading_data())
    llm = Scripted(choice={"entry_id": "wikidata", "measure_column": "number",
                           "params": params, "covers": "fully"})
    assert choose_catalogue(llm, item, need(item), question=QUESTION) is None


def test_web_candidates_returns_without_waiting_for_slow_worker(monkeypatch):
    from threading import Event
    from time import monotonic
    from brain import source

    release = Event()
    def stalled(*args, **kwargs):
        release.wait(3)
        return []
    monkeypatch.setattr(source, "wikipedia", stalled)
    item = Interpretation.model_validate(reading_data())
    start = monotonic()
    try:
        result = source.web_candidates(item, source.need(item), http=provider(), deadline=0.05)
        assert monotonic() - start < 1
        assert "Wikipedia (deadline reached)" in result["tried"]
        assert result["documents"] == []
    finally:
        release.set()


@pytest.mark.parametrize("measure", ["total number of episodes of each TV series",
                                     "total number of episodes of both television shows",
                                     "total number of their respective episodes"])
@pytest.mark.parametrize("end", [None, TODAY])
def test_reference_accepts_default_as_of_today(measure, end):
    item = Interpretation.model_validate(reading_data(
        measure=measure, time={"asked": "", "chosen": "all aired episodes up to today (both series have ended)",
                              "default_used": True, "start": None, "end": end}))
    result = reference.episode_answer(QUESTION, item, provider(), TODAY)
    assert result and result["table"]["rows"] == [["Alpha", 4], ["Beta", 5]]


@pytest.mark.parametrize("window", [
    {"asked": "as of 2020", "chosen": "2020", "default_used": False, "end": date(2020, 12, 31)},
    {"asked": "", "chosen": "2020", "default_used": True, "end": date(2020, 12, 31)},
    {"asked": "", "chosen": "today", "default_used": False, "end": TODAY},
    {"asked": "", "chosen": "since 2020", "default_used": True, "start": date(2020, 1, 1)},
])
def test_reference_does_not_ignore_historical_windows(window):
    item = Interpretation.model_validate(reading_data(time=window))
    assert reference.episode_answer(QUESTION, item, lambda _: pytest.fail("wrong date scope"), TODAY) is None


def test_reference_probe_replays_live_shape(monkeypatch, capsys):
    from scripts import reference_probe

    monkeypatch.setattr(reference_probe, "_today", lambda: TODAY)
    monkeypatch.setattr(reference_probe, "default_http_get", provider())
    assert reference_probe.main(["Alpha", "Beta"]) == 0
    out = capsys.readouterr().out
    assert "Route eligibility: ['Alpha', 'Beta']" in out
    assert "matched and counted all named series" in out
    assert "Beta has 1 more than Alpha" in out
