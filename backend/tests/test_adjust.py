"""Adjust ("tweak it"): controls come from the real columns, Python recomputes the sentence,
undo is dropping a step, calculations rerun with the person's new numbers."""
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import create_app
from brain import adjust, quick
from brain.adjust import Step, apply, base_choice, calc_inputs, controls, read_fact, recalc, time_axis
from brain.decision import Decision
from tests.test_brain import item

TEAMS = pd.DataFrame({
    "team": ["Alpha", "Beta", "Gamma", "Delta", "Alpha", "Beta", "Gamma", "Delta"],
    "league": ["North", "North", "South", "South"] * 2,
    "season": [2024] * 4 + [2025] * 4,
    "wins": [10, 14, 7, 12, 11, 9, 15, 8],
    "goals": [40, 52, 30, 45, 41, 38, 60, 33],
})
PLACES = pd.DataFrame({
    "place": ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"],
    "region": ["East", "East", "West", "West", "West"],
    "temperature": [30.4, 12.1, -5.3, 22.0, 18.5],
    "rainfall": [100.0, 800.0, 300.0, 50.0, 1200.0],
})


def rank(**over):
    base = dict(measure="temperature", comparison="rank", direction="highest",
                need={"row": "place", "columns": ["place", "temperature"]})
    return item(**{**base, **over})


def kinds(cs):
    return [c["kind"] for c in cs]


def test_controls_follow_the_columns_of_this_answer():
    fact = read_fact(PLACES, {}, rank(), {"column": "temperature"})
    cs = controls(PLACES, {}, "temperature", fact, time_axis(PLACES))
    assert kinds(cs) == ["filter", "cutoff", "measure", "group", "compare", "direction"]
    by = {c["kind"]: c for c in cs}
    assert [f["column"] for f in by["filter"]["columns"]] == ["region"]
    assert by["filter"]["columns"][0]["values"] == ["East", "West"]
    assert [m["column"] for m in by["measure"]["columns"]] == ["rainfall"]
    assert by["compare"]["values"] == sorted(PLACES["place"])


def test_no_controls_that_do_not_apply():
    one = pd.DataFrame({"place": ["A1", "B1", "C1"], "value": [3.0, 2.0, 1.0]})
    fact = read_fact(one, {}, rank(measure="value"), {"column": "value"})
    cs = controls(one, {}, "value", fact, time_axis(one))
    # No time column, one measure, no category that repeats: no window, measure switch or grouping.
    assert "window" not in kinds(cs) and "measure" not in kinds(cs) and "group" not in kinds(cs)
    assert "filter" not in kinds(cs)


def test_a_time_column_gives_a_window_and_years_cut_rows():
    axis = time_axis(TEAMS)
    assert axis["kind"] == "year" and axis["min"] == "2024" and axis["max"] == "2025"
    it = item(measure="wins", comparison="rank", direction="highest", need={"row": "team", "columns": ["team", "wins"]})
    data, it2, choice, labels = apply(TEAMS, {}, it, {"column": "wins"}, [Step(kind="window", column="season", start="2024", end="2024")])
    assert set(data["season"]) == {2024} and labels == ["Season: 2024 to 2024"]
    window = controls(TEAMS, {}, "wins", None, axis)[0]
    assert window["kind"] == "window" and window["axis"] == "year" and window["values"] == ["2024", "2025"]
    fact = read_fact(data, {}, it2, choice)
    assert fact["line"].startswith("Highest wins: Beta")


def test_only_the_latest_window_counts_so_it_can_widen_again():
    it = item(measure="wins", comparison="rank", direction="highest", need={"row": "team", "columns": ["team", "wins"]})
    steps = [Step(kind="window", column="season", start="2025", end="2025"),
             Step(kind="window", column="season", start="2024", end="2025")]
    data, *_ = apply(TEAMS, {}, it, {"column": "wins"}, steps)
    assert len(data) == len(TEAMS)


def test_filter_cutoff_measure_and_direction_recompute_the_sentence():
    it = rank()
    base = {"column": "temperature"}
    data, it2, choice, labels = apply(PLACES, {}, it, base, [Step(kind="filter", column="region", keep=["West"])])
    assert read_fact(data, {}, it2, choice)["line"].startswith("Highest temperature: Delta")
    data, it2, choice, _ = apply(PLACES, {}, it, base, [Step(kind="cutoff", column="rainfall", op=">=", value=300)])
    assert set(data["place"]) == {"Beta", "Gamma", "Epsilon"}
    data, it2, choice, _ = apply(PLACES, {}, it, base, [Step(kind="measure", column="rainfall")])
    assert read_fact(data, {}, it2, choice)["line"].startswith("Highest rainfall: Epsilon")
    data, it2, choice, _ = apply(PLACES, {}, it, base, [Step(kind="direction", direction="lowest")])
    assert read_fact(data, {}, it2, choice)["line"].startswith("Lowest temperature: Gamma")


def test_values_not_in_the_data_are_refused():
    with pytest.raises(adjust.Unusable):
        apply(PLACES, {}, rank(), {"column": "temperature"}, [Step(kind="filter", column="region", keep=["Nowhere"])])
    with pytest.raises(adjust.Unusable):
        apply(PLACES, {}, rank(), {"column": "temperature"}, [Step(kind="measure", column="place")])


def test_compare_and_group():
    data, it2, choice, labels = apply(PLACES, {}, rank(), {"column": "temperature"},
                                      [Step(kind="compare", values=["Alpha", "Gamma"])])
    fact = read_fact(data, {}, it2, choice)
    assert fact["kind"] == "versus" and "Alpha" in fact["line"] and "Gamma" in fact["line"]
    assert "35.7" in fact["line"]      # 30.4 - (-5.3), computed in Python
    it = item(measure="goals", comparison="rank", direction="highest", need={"row": "league", "columns": ["league", "goals"]})
    data, it2, choice, labels = apply(TEAMS, {}, it, {"column": "goals"}, [Step(kind="group", column="league", how="sum")])
    fact = read_fact(data, {}, it2, choice)
    assert fact["line"].startswith("Highest goals: North with 171") and labels == ["Totals by league"]


def test_the_shown_sentence_is_reproduced_before_any_change():
    it = item(measure="goals", comparison="rank", direction="highest", need={"row": "league", "columns": ["league", "goals"]})
    shown = quick.frame_fact(TEAMS, {}, it, "goals", "sum", "league")["line"]
    assert base_choice(TEAMS, {}, it, "goals", shown) == {"column": "goals", "answer_by": "sum", "group": "league"}
    assert base_choice(TEAMS, {}, it, "goals", "something else")["answer_by"] == "value"


PLAN = Decision.model_validate({
    "path": "compute", "money": True,
    "steps": [{"label": "Price after discount", "op": "decrease_percent", "a": "80", "b": "15"},
              {"label": "Total for the items", "op": "multiply", "a": "s1", "b": "3"}],
    "answer": "Three items cost ${s2} after the discount."})
ASKED = "A jacket costs $80 and is 15% off. What do 3 cost?"


def test_calculation_inputs_are_the_persons_numbers():
    assert [(i["value"], i["label"]) for i in calc_inputs(PLAN, ASKED)] == [
        ("80", "Price after discount — amount"), ("15", "Price after discount — percentage"), ("3", "Total for the items")]
    line, table = recalc(PLAN, ASKED, {})
    assert line == "Three items cost $204.00 after the discount."


def test_changing_an_input_recomputes_in_python():
    line, table = recalc(PLAN, ASKED, {"80": "100", "3": "2"})
    assert line == "2 items cost $170.00 after the discount."   # 100 * 0.85 * 2
    assert table["rows"][0][2] == "decrease_percent 100 15"
    with pytest.raises(adjust.Unusable):
        recalc(PLAN, ASKED, {"80": "lots"})


def test_step_names_are_never_rewritten():
    plan = Decision.model_validate({
        "path": "compute",
        "steps": [{"label": "Hours", "op": "multiply", "a": "1", "b": "8"},
                  {"label": "Days", "op": "multiply", "a": "s1", "b": "5"}],
        "answer": "That is {s2} hours."})
    line, table = recalc(plan, "1 person works 8 hours a day for 5 days", {"1": "2"})
    assert line == "That is 80 hours." and table["rows"][1][2] == "multiply s1 5"


# --- endpoints -------------------------------------------------------------

def client(tmp_path, monkeypatch, frame=PLACES):
    fetched = SimpleNamespace(rows=frame.values.tolist(), columns=list(frame.columns), units={"temperature": "°C"})
    monkeypatch.setattr(adjust, "get_entry", lambda key: SimpleNamespace(id=key))
    monkeypatch.setattr(adjust, "fetch_entry", lambda key, params, http: fetched)
    return TestClient(create_app(tmp_path / "adj.sqlite3", http_client=lambda url: (404, None)))


def test_open_adjust_and_undo_through_the_api(tmp_path, monkeypatch):
    api = client(tmp_path, monkeypatch)
    from tests.test_brain import reading
    shown = quick.frame_fact(PLACES, {"temperature": "°C"}, rank(), "temperature")["line"]
    body = {"question": "Which place is hottest?", "line": shown,
            "reading": reading(measure="temperature", comparison="rank", direction="highest",
                               need={"row": "place", "columns": ["place", "temperature"]}),
            "next": {"kind": "catalogue", "entry_id": "any", "params": {}, "numeric": "temperature"}}
    opened = api.post("/brain/adjust/open", json=body).json()
    assert opened["status"] == "answered" and opened["line"] == shown
    assert api.get(f"/datasets/{opened['dataset_id']}/adjust").status_code == 200   # partner's options API
    step = {"kind": "filter", "column": "region", "keep": ["West"]}
    changed = api.post("/brain/adjust", json={"adjust_id": opened["adjust_id"], "steps": [step]}).json()
    assert changed["line"].startswith("Highest temperature: Delta") and changed["labels"][0].startswith("Only rows where")
    undone = api.post("/brain/adjust", json={"adjust_id": opened["adjust_id"], "steps": []}).json()
    assert undone["line"] == shown
    typed = api.post("/brain/adjust/text", json={"adjust_id": opened["adjust_id"], "steps": [], "text": "only East"}).json()
    assert typed == {"status": "step", "step": {"kind": "filter", "column": "region", "keep": ["East"]}}
    bad = api.post("/brain/adjust", json={"adjust_id": opened["adjust_id"],
                                          "steps": [{"kind": "filter", "column": "region", "keep": ["Mars"]}]}).json()
    assert bad["status"] == "unusable"


def test_the_year_lead_of_the_shown_answer_is_kept(tmp_path, monkeypatch):
    frame = PLACES.assign(year=2025)
    api = client(tmp_path, monkeypatch, frame)
    from tests.test_brain import reading
    shown = "2025 — " + quick.frame_fact(frame, {"temperature": "°C"}, rank(), "temperature")["line"]
    body = {"question": "Which place is hottest?", "line": shown,
            "reading": reading(measure="temperature", comparison="rank", direction="highest",
                               need={"row": "place", "columns": ["place", "temperature"]}),
            "next": {"kind": "catalogue", "entry_id": "any", "params": {}, "numeric": "temperature"}}
    opened = api.post("/brain/adjust/open", json=body).json()
    assert opened["line"] == shown
    step = {"kind": "direction", "direction": "lowest"}
    changed = api.post("/brain/adjust", json={"adjust_id": opened["adjust_id"], "steps": [step]}).json()
    assert changed["line"].startswith("2025 — Lowest temperature")


def test_calc_endpoint(tmp_path, monkeypatch):
    api = client(tmp_path, monkeypatch)
    ref = adjust.remember_calc(PLAN, ASKED)
    out = api.post("/brain/adjust/calc", json={"calc_id": ref["calc_id"], "inputs": {"15": "25"}}).json()
    assert out["line"] == "Three items cost $180.00 after the discount."


def test_adjusted_savings_chart_uses_recalculated_values(tmp_path, monkeypatch):
    api = client(tmp_path, monkeypatch)
    plan = Decision.model_validate({"path": "compute", "finance": {
        "kind": "savings", "amount": "1500", "rate": "0", "years": "1",
        "per_year": "12", "start": "0", "currency": "₹"}})
    ref = adjust.remember_calc(plan, "Save ₹1500 per month for 1 year at 0% interest, 12 periods.")
    out = api.post("/brain/adjust/calc", json={"calc_id": ref["calc_id"], "inputs": {"1500": "2500"}}).json()
    assert out["status"] == "answered"
    assert "30,000" in out["line"]
    assert out["chart"]["view"]["points"][-1]["y"] == 30000
    assert out["chart"]["view"]["points"][0]["y"] == 0


def test_simultaneous_calculation_edits_do_not_cascade():
    line, table = recalc(PLAN, ASKED, {"80": "15", "15": "20"})
    assert line == "Three items cost $36.00 after the discount."
    assert table["rows"][0][2] == "decrease_percent 15 20"
    # Requests may not introduce edits to implicit constants or unknown operands.
    with pytest.raises(adjust.Unusable):
        recalc(PLAN, ASKED, {"100": "150"})


def test_adjustment_replaces_negative_operand_without_retaining_old_sign():
    plan = Decision.model_validate({"path": "compute", "steps": [
        {"label": "Total", "op": "add", "a": "-5", "b": "3"}], "answer": "Result: {s1}."})
    line, _ = recalc(plan, "Add -5 and 3", {"-5": "10"})
    assert line == "Result: 13."


def test_finance_edits_preserve_period_frequency_and_default_start():
    plan = Decision.model_validate({"path": "compute", "finance": {
        "kind": "savings", "amount": "100", "rate": "0", "years": "12", "per_year": "12", "start": "0"}})
    _, _, updated = adjust.recalc_with_plan(plan, "Save 100 per month for 12 years at 0%", {"12": "2", "0": "3"})
    assert updated.finance.years == "2" and updated.finance.rate == "3"
    assert updated.finance.per_year == "12" and updated.finance.start == "0"
    ambiguous = plan.model_copy(update={"finance": plan.finance.model_copy(update={"amount": "12"})})
    assert "12" not in {i["value"] for i in calc_inputs(ambiguous, "Save 12 per month for 12 years at 0%")}
