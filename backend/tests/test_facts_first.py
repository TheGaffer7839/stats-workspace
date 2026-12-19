"""Facts-first brain (ops 050): facts instead of table layouts, honest partial answers, safe direct fetch."""
from brain import facts, interpret, reader
from brain.interpret import Interpretation
from test_brain import reading


def _item(**kw):
    return Interpretation.model_validate(reading(**kw))


def test_facts_come_from_the_interpretation_one_per_thing():
    item = _item(comparison="versus", measure="height", entities=[
        {"name": "Alpha Tower", "kind": "other", "status": "real"},
        {"name": "Beta Tower", "kind": "other", "status": "real"},
        {"name": "Nowhere Tower", "kind": "other", "status": "nonexistent"}])
    fs = facts.facts(item)
    assert [(f["thing"], f["measure"]) for f in fs] == [("Alpha Tower", "height"), ("Beta Tower", "height")]
    assert "one row per" not in facts.summary(fs)


def test_model_facts_are_used_when_given():
    item = _item(measure="growth", facts=[{"thing": "Rent", "measure": "annual change", "period": "2015-2025", "unit": "%"},
                                         {"thing": "Wages", "measure": "annual change", "period": "2015-2025", "unit": "%"}])
    assert facts.summary(facts.facts(item)) == "Rent annual change (%); Wages annual change (%) · 2015-2025"


def test_time_slip_check_ignores_ordinary_words():
    data = {"issues": [], "entities": [], "time": {"asked": "last increase"}}
    assert interpret.no_silent_repair(data, "when did they last raise the price") == []
    data = {"issues": [], "entities": [], "time": {"asked": "last month"}}
    issues = interpret.no_silent_repair(data, "sales in the last mnth")
    assert issues and issues[0]["kind"] == "typo"


def test_direct_fetch_only_from_trusted_public_https_hosts():
    assert reader.trusted("https://www.ons.gov.uk/economy")
    assert reader.trusted("https://en.wikipedia.org/wiki/Alpha")
    assert reader.trusted("https://www.reuters.com/markets/")
    for url in ("http://en.wikipedia.org/wiki/Alpha", "https://127.0.0.1/", "https://localhost/x",
                "https://metadata.google.internal/", "https://example.org/a", "https://user:pw@www.bbc.co.uk/",
                "https://wikipedia.org.attacker.net/"):
        assert not reader.trusted(url), url


def test_untrusted_redirects_are_not_followed():
    handler = reader._TrustedRedirects()
    assert handler.redirect_request(None, None, 302, "", {}, "http://169.254.169.254/latest") is None
    assert handler.redirect_request(None, None, 302, "", {}, "https://evil.example/") is None


def test_nothing_found_names_the_facts_not_a_table(monkeypatch):
    item = _item(comparison="versus", measure="height", entities=[
        {"name": "Alpha Tower", "kind": "other", "status": "real"},
        {"name": "Beta Tower", "kind": "other", "status": "real"}])
    docs = [{"text": "Unrelated text without figures. " * 20, "title": "Gamma", "url": "https://en.wikipedia.org/wiki/Gamma"}]
    monkeypatch.setattr(reader, "retrieve", lambda *a: (docs, ["Wikipedia: Gamma"]))
    monkeypatch.setattr(reader, "read", lambda *a: [])
    result = reader.answer(None, "Which is taller, Alpha Tower or Beta Tower?", item, None)
    assert result["status"] == "missing"
    assert result["line"].startswith("I couldn’t find Alpha Tower height; Beta Tower height")
    assert "Gamma" in result["line"] and "row" not in result["line"] and result["options"] == []


# ---------------------------------------------------------------- 057: series, analysis, offers
from brain import analysis, tables


def test_html_tables_and_numbers():
    html = ("<table class='wikitable'><caption>Population</caption><tr><th>Year</th><th>Pop.</th><th>±%</th></tr>"
            "<tr><td>2000</td><td>38,263,303<sup>[1]</sup></td><td>-</td></tr><tr><td>2010</td><td>38,529,866</td><td>+0.7%</td></tr>"
            "<tr><td>2020</td><td>38,265,013</td><td>-0.7%</td></tr></table>")
    t = tables.tables(html)[0]
    assert t["columns"] == ["Year", "Pop.", "±%"] and t["rows"][0][:2] == ["2000", "38,263,303"]
    assert tables.number_of("8,7 millions") == 8_700_000 and tables.number_of("38,623,119") == 38_623_119
    assert reader._strip('speed":{"wt":"{{convert|17,500|mph}}"} done').split() == ["speed\":", "done"] or "{{" not in reader._strip("a {{convert|1|km}} b")


def test_series_is_read_from_the_picked_table_every_value_in_the_window(monkeypatch):
    item = _item(comparison="over time", measure="population",
                 entities=[{"name": "Alpha", "kind": "country", "status": "real"}])
    item = item.model_copy(update={"time": item.time.model_copy(update={"start": __import__("datetime").date(2005, 1, 1),
                                                                        "end": __import__("datetime").date(2020, 12, 31)})})
    rows = [[str(y), f"{1000 + y:,}", "x"] for y in range(2000, 2023)]
    docs = [{"title": "Alpha", "url": "https://en.wikipedia.org/wiki/Alpha", "text": "",
             "tables": [{"caption": "Population", "columns": ["Year", "Population", "Note"], "rows": rows}]}]
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Pick(doc=0, table=0, time_column="Year", value_column="Population"))
    got = reader.series_rows(None, item, docs)
    assert [r["date"] for r in got] == [str(y) for y in range(2005, 2021)]
    assert got[0]["value"] == "3,005" and got[0]["item"] == "Alpha"
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Pick(doc=0, table=0, time_column="Year", value_column="Invented"))
    assert reader.series_rows(None, item, docs) == []


def test_analysis_runs_on_the_answer_rows_and_offers_what_it_found():
    item = _item(comparison="over time", measure="population",
                 entities=[{"name": "Alpha", "kind": "country", "status": "real"}])
    rows = [{"item": "Alpha", "date": str(y), "value": f"{100 + 2 * (y - 2000)}", "unit": "", "quote": "q",
             "url": "https://en.wikipedia.org/wiki/Alpha", "title": "Alpha"} for y in range(2000, 2011)]
    out = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": rows, "layers": {"headline": "x", "not_found": []}},
                          "how has the population of Alpha changed", item)
    assert len(out["data"]["rows"]) == 11 and out["chart"]["kind"] == "line"
    assert out["line"].startswith("Alpha: 100 in 2000 to 120 in 2010 (+20.0%)")
    assert any("rising" in f for f in out["analysis"]["findings"])
    kinds = {o["kind"] for o in out["analysis"]["offers"]}
    assert {"chart", "tweak", "analysis", "drill"} <= kinds
    assert out["next"]["kind"] == "rows"


def test_versus_numbers_get_bars_a_gap_and_head_to_head():
    item = _item(comparison="versus", measure="height", entities=[
        {"name": "Alpha", "kind": "other", "status": "real"}, {"name": "Beta", "kind": "other", "status": "real"}])
    rows = [{"item": "Alpha", "date": "", "value": "300 m", "unit": "m", "quote": "q", "url": "u", "title": "Alpha"},
            {"item": "Beta", "date": "", "value": "200 m", "unit": "m", "quote": "q", "url": "u", "title": "Beta"}]
    out = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": rows}, "which is taller", item)
    assert out["chart"]["kind"] in ("bars", "pair")
    assert any("1.50×" in f for f in out["analysis"]["findings"])
    offers = out["analysis"]["offers"]
    assert any(o["kind"] == "head_to_head" for o in offers)
    assert not any(o["kind"] == "drill" for o in offers)      # a height does not change over time


def test_ambiguity_with_a_default_answers_and_states_the_assumption():
    from brain.routes import reading_json, reading_in
    doubt = [{"kind": "ambiguous", "message": "Read 'football' as soccer.", "options": ["American football"], "stop": True}]
    item = _item(issues=doubt, entities=[{"name": "Alpha", "kind": "team", "status": "real"}])
    out = reading_json(item, "q")
    assert out["blocking"] is False and out["issues"][0]["severity"] == "info" and out["issues"][0]["stop"] is False
    assert out["assumption"] == {"text": "Read 'football' as soccer.", "alternative": "American football"}
    Interpretation.model_validate(reading_in(out))      # the page can send it back unchanged


# ---------------------------------------------------------------- 064 fixes
def test_ranges_and_scale_words_are_not_bare_numbers():
    assert tables.range_of("between 17 and 21 million") == (17e6, 21e6)
    assert tables.range_of("2010–2020") is None and tables.range_of("2019-20") is None
    assert tables.number_of("US$2.5 bn") == 2.5e9 and tables.number_of("443.2 m (1,454 ft)") == 443.2
    rows = [{"item": "Cityx", "date": "2018", "value": "some 23.5 million"},
            {"item": "Cityx", "date": "2025", "value": "between 17 and 21 million"},
            {"item": "Cityx", "date": "2022", "value": "roughly 28 million"}]
    out = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": rows}, "how many live in Cityx", None)
    assert out["line"] == "x"                                    # estimates from several sources are not a trend
    assert out["analysis"]["findings"] == ["Cityx: sources give 17,000,000 to 28,000,000."]
    assert not out.get("chart"), "independent estimates must not authorize a trend"
    assert out["data"]["columns"][-3:] == ["low", "high", "raw_value"]
    assert out["data"]["rows"][1][2] == 19e6
    assert out["data"]["rows"][1][-3:] == [17e6, 21e6, "between 17 and 21 million"]
    assert out["data"]["rows"][0][-3:] == [None, None, "some 23.5 million"]



def test_percent_series_keeps_its_unit():
    item = _item(comparison="over time", measure="rate", entities=[{"name": "Alpha", "kind": "country", "status": "real"}])
    rows = [{"item": "Alpha", "date": str(y), "value": str(10 - y + 2000), "unit": "Percent", "quote": "q", "url": "u",
             "title": "t", "from_table": "x"} for y in range(2000, 2006)]
    out = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": rows}, "q", item)
    assert out["line"].startswith("Alpha: 10% in 2000 to 5% in 2005")
    assert "points" in out["analysis"]["findings"][0]


def test_wide_tables_with_years_across_the_top_become_series():
    t = {"caption": "Deliveries", "columns": ["Model", "2019", "2020", "2021", "2022"],
         "rows": [["Total", "367,500", "499,550", "936,222", "1,313,851"], ["Other", "1", "2", "3", "4"]]}
    got = tables.series_tables([{"tables": [t]}])
    assert got and got[0][2]["columns"] == ["Model", "Total", "Other"] and got[0][2]["rows"][0] == ["2019", "367,500", "1"]


def test_every_numeric_answer_gets_analysis_offers():
    lookup = {"status": "answered", "kind": "lookup", "line": "Alpha (2025): 2,670.3 USD.",
              "table": {"columns": ["country", "year", "unit", "value"], "rows": [["Alpha", 2025, "current USD", 2670.3]]},
              "next": {"kind": "catalogue", "numeric": "value"},
              "offers": [{"kind": "trend", "label": "Trend over time", "question": "How has it changed?"}]}
    out = analysis.attach(lookup, "q", None)
    kinds = [o["kind"] for o in out["analysis"]["offers"]]
    assert "tweak" in kinds and "drill" in kinds
    passage = analysis.attach({"status": "answered", "kind": "passage", "line": "about 65%.",
                               "offers": [{"kind": "trend", "label": "T", "question": "Q?"}]}, "q", None)
    assert passage["analysis"]["offers"][0]["kind"] == "drill"
    assert "analysis" not in analysis.attach({"status": "answered", "kind": "passage", "line": "Paris."}, "q", None)


def test_series_wanted_only_for_an_asked_span():
    item = _item(comparison="lookup")
    assert not analysis.wants_series(item)                       # shape alone, default time: no refetch
    assert analysis.wants_series(_item(comparison="over time"))
    assert not analysis.wants_series(_item(comparison="versus"))


def test_a_row_labelled_as_the_other_side_never_counts_for_this_side():
    rows = [{"item": "Beta", "value": "5", "quote": "Alpha is long; 5 km.", "title": "Alpha", "url": "https://en.wikipedia.org/wiki/Alpha"}]
    assert reader._grounded("Alpha", ["Alpha", "Beta"], rows) == []


def _observation(thing, quote, value, unit="", date=""):
    return {"item": thing, "quote": quote, "value": value, "unit": unit, "date": date,
            "title": thing, "url": "https://en.wikipedia.org/wiki/" + thing}


def test_same_subject_distinct_periods_and_measures_stay_distinct():
    item = _item(facts=[
        {"thing": "Alpha", "measure": "population", "period": "2024", "unit": "people"},
        {"thing": "Alpha", "measure": "population", "period": "2025", "unit": "people"},
        {"thing": "Alpha", "measure": "parliament seats", "period": "2024", "unit": ""},
    ])
    row = _observation("Alpha", "Alpha population in 2024: 1,200 people.", "1,200", "people", "2024")
    found, missing, kept = reader.by_fact(item, [row])
    assert len(facts.facts(item)) == 3
    assert [f["period"] for f in found] == ["2024"]
    assert len(missing) == 2 and kept[0]["fact_measure"] == "population"


def test_same_fact_with_distinct_units_not_deduplicated():
    item = _item(facts=[{"thing": "Alpha", "measure": "height", "unit": u} for u in ("m", "ft")])
    assert len(facts.facts(item)) == 2


def test_reader_rejects_unrelated_measure_even_on_own_page():
    item = _item(facts=[{"thing": "Alpha", "measure": "launch mass", "unit": "kg"}])
    row = _observation("Alpha", "Alpha launched in 2020.", "2020", date="2020")
    assert not reader.by_fact(item, [row])[2]


def test_reader_rejects_value_from_wrong_clause_or_unit():
    item = _item(facts=[{"thing": "Alpha", "measure": "mass", "unit": "kg"}])
    assert not reader.by_fact(item, [_observation("Alpha", "Mass: 100 kg; length: 10 m.", "10", "kg")])[2]
    assert not reader.by_fact(item, [_observation("Alpha", "Mass: 100 lb.", "100", "kg")])[2]


def test_series_rejects_date_column_as_value_and_wrong_metric(monkeypatch):
    item = _item(comparison="over time", measure="population",
                 entities=[{"name": "Alpha", "kind": "country", "status": "real"}])
    docs = [{"title": "Alpha", "url": "https://en.wikipedia.org/wiki/Alpha", "text": "",
             "tables": [{"caption": "Population", "columns": ["Year", "Population", "Seats"],
                         "rows": [[str(y), str(y * 10), "12"] for y in range(2020, 2024)]}]}]
    for column in ("Year", "Seats"):
        monkeypatch.setattr(reader, "structured", lambda *a: reader.Pick(doc=0, table=0, time_column="Year", value_column=column))
        assert reader.series_rows(None, item, docs) == []


def test_incompatible_units_or_measures_never_produce_shared_axis():
    for second in (_observation("Beta", "Height 100 ft", "100 ft", "ft"),
                   {**_observation("Beta", "Depth 10 m", "10 m", "m"), "fact_measure": "depth"}):
        rows = [{**_observation("Alpha", "Height 20 m", "20 m", "m"), "fact_measure": "height"}, second]
        if "fact_measure" not in second:
            second["fact_measure"] = "height"
        answer = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": rows}, "q", None)
        assert "chart" not in answer and "data" not in answer and answer["next"] is None
        assert answer["rows"] == rows and answer["analysis"]["findings"] == []


def test_dual_unit_value_uses_the_stated_unit_not_the_first_number():
    row = _observation("Alpha", "Height 305 feet (93 metres).", "305 feet (93 metres)", "m")
    out = analysis.enrich({"status": "answered", "kind": "read", "line": "x", "rows": [row]}, "q", None)
    assert out["data"]["rows"][0][2:4] == [93.0, "m"]
    assert out["rows"][0]["value"] == row["value"]


def test_reader_rejects_unit_belonging_to_another_number_in_same_clause():
    item = _item(facts=[{"thing": "Alpha", "measure": "mass", "unit": "kg"}])
    row = _observation("Alpha", "Alpha has a mass of 100 kg and was built in 2019.", "2019", "kg")
    assert not reader.by_fact(item, [row])[2]


def test_conflicting_entity_readings_do_not_rank_an_arbitrary_latest_row():
    rows = [_observation("Alpha", "Height 20 m", "20 m", "m"),
            _observation("Alpha", "Height 30 m", "30 m", "m"),
            _observation("Beta", "Height 25 m", "25 m", "m")]
    answer = analysis.enrich({"status": "answered", "line": "x", "rows": rows}, "q", None)
    assert "chart" not in answer and answer["analysis"]["findings"] == []


def test_relationship_builds_its_own_joined_table(monkeypatch):
    item = _item(comparison="relationship", measure="", entities=[], facts=[
        {"thing": "", "measure": "GDP per capita", "period": "latest", "unit": "USD"},
        {"thing": "", "measure": "happiness score", "period": "latest", "unit": ""}])
    names = [f"Land{i}" for i in range(15)]
    docs = [{"title": "List of countries by GDP per capita", "url": "https://en.wikipedia.org/wiki/A", "text": "",
             "tables": [{"caption": "GDP per capita", "columns": ["Country", "GDP per capita"],
                         "rows": [[n, f"{1000 * (i + 1):,}"] for i, n in enumerate(names)]}]},
            {"title": "World Happiness Report", "url": "https://en.wikipedia.org/wiki/B", "text": "",
             "tables": [{"caption": "Happiness score", "columns": ["Country", "Happiness score"],
                         "rows": [[n + "[1]", str(3 + i * 0.2)] for i, n in enumerate(names)]}]}]
    picks = iter([reader.RowPick(doc=0, table=0, label_column="Country", value_column="GDP per capita"),
                  reader.RowPick(doc=1, table=0, label_column="Country", value_column="Happiness score")])
    monkeypatch.setattr(reader, "structured", lambda *a: next(picks))
    out = reader.cross_section(None, item, docs)
    assert out and out["chart"]["kind"] == "scatter" and len(out["data"]["rows"]) == 15
    assert "positive association" in out["line"]
def test_interpretation_tolerates_null_optional_strings_and_oversized_lists():
    import json
    from datetime import date
    raw = reading(
        measure="a" * 160,
        topic=None,
        time={"asked": None, "chosen": "all years", "default_used": True, "start": "2013", "end": ""},
        need={"row": "exam year", "columns": [f"col_{i}" for i in range(14)]},
        facts=[{"thing": None, "measure": f"metric {i}", "period": None, "unit": None} for i in range(9)],
    )
    parsed = Interpretation.model_validate_json(json.dumps(raw))
    assert len(parsed.measure) == 120 and parsed.topic == ""
    assert parsed.time.start == date(2013, 1, 1) and parsed.time.end is None
    assert len(parsed.need.columns) == 10 and len(parsed.facts) == 6
    assert parsed.facts[0].thing == "" and parsed.facts[0].period == ""


def test_measure_matches_ignores_parentheticals_and_prepositions_without_losing_strictness():
    from brain import grounding
    assert grounding.measure_matches(
        "largest documented viewing audience (single event peak and cumulative)",
        "The final was watched by 1.5 billion viewers globally.",
    )
    assert grounding.measure_matches("life expectancy at birth", "Overall life expectancy is 84 years.")
    assert not grounding.measure_matches("launch mass", "Alpha launched in 2020.")
    assert not grounding.measure_matches("parliament seats", "Population of Alpha is 340 million.")


def test_cumulative_and_as_of_periods_do_not_reject_undated_or_prior_totals():
    from brain import grounding
    assert grounding.period_matches("career to 2026-12-19", "", "Scored over 850 senior career goals.")
    assert grounding.period_matches("all time to 2026", "2022", "Watched by 1.5 billion viewers in 2022.")
    assert not grounding.period_matches("career to 2024", "2025", "Total in 2025 was 900.")
    # Explicit single-year asks remain strictly matched.
    assert not grounding.period_matches("2025", "2024", "In 2024 the count was 600.")
    assert grounding.period_matches("2025", "2025", "In 2025 the count was 630.")
