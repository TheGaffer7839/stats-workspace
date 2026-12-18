"""Advanced mode: column types, shapes, method fit, what's-missing wording,
the plan → confirm → run path and the offline demo. No model, no network."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

import advanced
from api import create_app
from llm.planning import Candidate, validate_candidate
from registry import METHODS
from registry.catalogue import catalogue
from sources import get_entry


class Boom:
    """Advanced mode must never call the model."""

    def complete(self, messages, max_tokens=None):
        raise AssertionError("advanced mode called the model")


def no_net(url):
    raise AssertionError(f"network call attempted: {url}")


def app(tmp_path):
    return TestClient(create_app(tmp_path / "adv.sqlite3", llm_client=Boom(), http_client=no_net))


def students():
    return pd.read_csv(advanced.DEMO_FILE)


def talk_time():
    return pd.DataFrame({
        "day": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
        "talk_time_min": [120.0, 90.0, 240.0, 420.0, 30.0, 10.0, 0.0],
    })


def fx_like(days=90):
    start = date(2025, 11, 3)
    rng = np.random.default_rng(1)
    rows = []
    for i in range(days):
        d = start + timedelta(days=i)
        rows.append([d.isoformat(), 1.05 + 0.0006 * i + rng.normal(0, 0.002), d.year])
    return pd.DataFrame(rows, columns=["date", "rate", "year"])


def by_method(result):
    return {(s["method"], tuple(sorted(s["column_roles"].items()))): s for s in result["suggestions"]}


# ---------------------------------------------------------------------------
# Column types and shapes
# ---------------------------------------------------------------------------


def test_column_types_cover_every_kind():
    df = pd.DataFrame({
        "date": ["2024-01-0%d" % i for i in range(1, 9)],
        "cohort": [2024, 2025] * 4,
        "day": ["mon", "tue", "wed", "thu", "fri", "sat", "sun", "mon"],
        "answered": ["yes", "no"] * 4,
        "won": [0, 1] * 4,
        "views": [10, 20, 30, 40, 50, 60, 70, 80],
        "price": [1.5, 2.0, 3.5, 2.0, 1.0, 4.0, 2.5, 3.0],
        "talk_time_min": [5, 10, 15, 20, 25, 30, 35, 40],
        "city": ["Paris", "Rome", "Oslo", "Lima", "Kyiv", "Bern", "Riga", "Doha"],
        "rank": [1, 2, 3, 4, 5, 6, 7, 8],
        "student_id": ["S%d" % i for i in range(8)],
        "weight": [60.1, 70.2, 80.3, 65.4, 75.5, 85.6, 62.7, 72.8],
        "team": ["a", "b", "a", "b", "c", "c", "a", "b"],
    })
    units = {"price": "$", "talk_time_min": "min"}
    types = {c["name"]: c["type"] for c in advanced.describe_columns(df, units, {})}
    assert types == {
        "date": "date/time", "cohort": "date/time", "day": "category",
        "answered": "yes/no", "won": "yes/no", "views": "count", "price": "money",
        "talk_time_min": "duration", "city": "place", "rank": "rank",
        "student_id": "text", "weight": "number", "team": "category",
    }
    assert set(types.values()) == set(advanced.COLUMN_TYPES)


def test_catalogue_schema_kinds_map_to_types():
    df = fx_like(10)
    entry = get_entry("fx-frankfurter")
    schema = {s["name"]: s for s in entry.schema}
    types = {c["name"]: c["type"] for c in advanced.describe_columns(df, {"rate": "USD per EUR"}, schema)}
    assert types == {"date": "date/time", "rate": "number", "year": "date/time"}


def test_shapes():
    shapes = lambda df, u={}: {s["shape"] for s in advanced.infer_shapes(df, advanced.describe_columns(df, u, {}))}  # noqa: E731
    assert "over time" in shapes(fx_like(10))
    assert "over time" in shapes(talk_time(), {"talk_time_min": "min"})
    assert "entities with attributes" in shapes(students())
    counts = pd.DataFrame({"browser": ["chrome", "firefox", "safari"], "visits": [120, 40, 60]})
    assert "counts by category" in shapes(counts)
    ranks = pd.DataFrame({"rank": [1, 2, 3, 4], "club": ["a", "b", "c", "d"], "points": [80.0, 70.0, 66.0, 50.0]})
    assert "rankings" in shapes(ranks)
    events = pd.DataFrame({"shot_distance": [5.0, 11.0, 20.0, 8.0], "goal": [1, 0, 0, 1]})
    assert "events" in shapes(events)


# ---------------------------------------------------------------------------
# Method fit: rules first, then a dry run, nothing offered that can't run
# ---------------------------------------------------------------------------


def test_students_get_group_correlation_chi_square_and_probability():
    r = advanced.suggest(students(), advanced.DEMO["units"], dataset_hash="h")
    found = by_method(r)
    assert ("welch_t", (("group", "class_time"), ("value", "score"))) in found
    assert ("pearson", (("x", "study_hours"), ("y", "score"))) in found
    chi = found[("chi_square", (("col", "cohort"), ("count", "count"), ("row", "class_time")))]
    assert chi["derive"] == {"crosstab": ["class_time", "cohort"]}
    methods = {s["method"] for s in r["suggestions"]}
    assert {"empirical_threshold", "conditional_probability", "distribution_tail"} <= methods
    assert r["threshold"]["column"] == "score" and r["ranked_by"] == "rules"
    # Every suggestion is a real registry method whose roles validate on the data.
    for s in r["suggestions"]:
        assert s["method"] in METHODS
        data = advanced.derive_table(students(), s["derive"])
        validate_candidate(Candidate(method=s["method"], why="t", column_roles=s["column_roles"],
                                     params=s["params"], rank=1), s["sampling"], data)
        assert s["question"].endswith("?") and s["tells"]


def test_two_time_points_is_a_missing_card_not_a_suggestion():
    r = advanced.suggest(students(), advanced.DEMO["units"], dataset_hash="h")
    assert "linear_trend" not in {s["method"] for s in r["suggestions"]}
    card = next(m for m in r["missing"] if m["methods"] == ["linear_trend"])
    assert card["missing"] == "A trend needs at least 3 distinct time points; this column has 2."
    assert "compare the periods directly (offered above, by cohort)" in card["fix"]


def test_time_series_gets_a_trend_and_period_comparison():
    r = advanced.suggest(fx_like(90), {"rate": "USD per EUR"}, get_entry("fx-frankfurter"),
                         dataset_hash="h")
    found = by_method(r)
    trend = found[("linear_trend", (("time", "date"), ("value", "rate")))]
    assert trend["sampling"] == "repeated"
    assert ("welch_t", (("group", "year"), ("value", "rate"))) in found
    assert r["shapes"][0]["shape"] == "over time"


def test_linear_trend_method_reports_slope_per_year():
    df = fx_like(90)
    m = METHODS["linear_trend"]("s", "q", "h")
    from contract import Design, Variable
    design = Design(sampling="repeated", confirmed=True,
                    variables=[Variable(role="time", name="date"), Variable(role="value", name="rate")])
    res = m.run(df, design, {})
    stats = {s.name: s for s in res.stats}
    assert res.status in ("success", "warning")
    assert stats["slope"].unit == "per year"
    assert 0.15 < stats["slope"].value < 0.30  # 0.0006 a day ≈ 0.22 a year
    assert res.test.p < 0.001
    assert any(a.check.startswith("Independent residuals") for a in res.assumptions)
    assert "linear_trend" in {m["id"] for m in catalogue()}


# ---------------------------------------------------------------------------
# What's missing: plain wording, exact numbers, a fix
# ---------------------------------------------------------------------------


def test_talk_time_every_day_thin():
    r = advanced.suggest(talk_time(), {"talk_time_min": "min"}, dataset_hash="h")
    methods = {s["method"] for s in r["suggestions"]}
    assert {"empirical_threshold", "distribution_tail", "describe"} <= methods
    assert not methods & {"conditional_probability", "one_way_anova", "kruskal"}
    card = r["missing"][0]
    assert card["kind"] == "small-n"
    assert card["missing"] == (
        "Every day has only 1 row (Monday, Tuesday, Wednesday and 4 more); "
        "at least 5 per group are needed."
    )
    assert card["fix"] == "Add more weeks so each day has 5 or more, or compare weekdays vs weekends."
    assert {"conditional_probability", "one_way_anova"} <= set(card["methods"])
    # Questions use the column without its unit suffix.
    assert any(s["question"] == "How often is talk time above 90 min?" for s in r["suggestions"])


def test_one_thin_day_is_marked_but_still_offered():
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "sunday"] * 5 + ["saturday"]
    df = pd.DataFrame({"day": days, "minutes": np.linspace(10, 300, len(days))})
    r = advanced.suggest(df, {"minutes": "min"}, dataset_hash="h")
    cond = next(s for s in r["suggestions"] if s["method"] == "conditional_probability")
    assert "Saturday has 1 row; at least 5 per group are needed." in cond["caveats"]
    note = next(m for m in r["missing"] if m["key"] == "thin:day")
    assert note["fix"] == "Add more Saturdays, or compare weekdays vs weekends."
    # A 1-row group cannot be compared by ANOVA: that stays a missing card.
    assert "one_way_anova" in note["methods"]


def test_sufficiency_and_grid_messages_become_cards():
    df = fx_like(3)
    r = advanced.suggest(df, {}, get_entry("fx-frankfurter"), dataset_hash="h")
    suff = next(m for m in r["missing"] if m["kind"] == "sufficiency")
    assert suff["missing"].startswith("only 3 rows; at least 5 business days")
    assert suff["fix"] == "Fetch a longer range so there are at least 5 rows."
    grid = next(m for m in r["missing"] if m["kind"] == "grid")
    assert grid["missing"] == "'rate' has only 3 numeric values; the grid needs at least 5."


def test_no_numeric_column_says_so():
    df = pd.DataFrame({"colour": ["red", "blue"] * 5, "size": ["s", "m", "l", "s", "m"] * 2})
    r = advanced.suggest(df, {}, dataset_hash="h")
    assert r["missing"][0]["key"] == "no-measure"
    assert {s["method"] for s in r["suggestions"]} <= {"chi_square"}


# ---------------------------------------------------------------------------
# API: offline demo, suggest, plan → confirm → run, integrity
# ---------------------------------------------------------------------------


def test_demo_path_offline_end_to_end(tmp_path):
    client = app(tmp_path)
    demo = client.post("/demo/students")
    assert demo.status_code == 200, demo.text
    d = demo.json()
    assert d["analysis"]["numeric"] == "score" and d["analysis"]["group"] == "class_time"
    assert d["entry"] is None and d["meta"] == {"offline": True}
    sug = client.post(f"/datasets/{d['dataset_id']}/advanced/suggest", json={"numeric": "score"})
    assert sug.status_code == 200, sug.text
    s = sug.json()
    assert len(s["suggestions"]) >= 3 and len(s["missing"]) >= 1
    # Dry runs are not stored: nothing in the session history yet.
    assert client.get(f"/sessions/{d['session_id']}/history").json() == []
    pick = next(x for x in s["suggestions"] if x["method"] == "welch_t"
                and x["column_roles"]["group"] == "class_time")
    plan = client.post(f"/datasets/{d['dataset_id']}/advanced/plan", json={
        "session_id": d["session_id"], **{k: pick[k] for k in
                                          ("method", "column_roles", "params", "sampling", "question", "tells")},
    })
    assert plan.status_code == 200, plan.text
    p = plan.json()
    assert p["dataset_id"] == d["dataset_id"] and len(p["plan"]["candidates"]) == 1
    run = client.post(f"/plan/{p['plan']['plan_id']}/confirm", json={"candidate_rank": 1})
    assert run.status_code == 200, run.text
    result = run.json()
    assert result["method"] == "welch_t" and result["status"] in ("success", "warning")
    assert result["test"]["p"] < 0.05
    assert result["design"]["details"]["plan_id"] == p["plan"]["plan_id"]
    integrity = client.get(f"/sessions/{d['session_id']}/integrity").json()
    assert integrity["family_id"] == d["session_id"]
    assert len(client.get(f"/sessions/{d['session_id']}/history").json()) == 1


def test_derived_crosstab_runs_chi_square(tmp_path):
    client = app(tmp_path)
    d = client.post("/demo/students").json()
    s = client.post(f"/datasets/{d['dataset_id']}/advanced/suggest", json={}).json()
    chi = next(x for x in s["suggestions"] if x["method"] == "chi_square")
    plan = client.post(f"/datasets/{d['dataset_id']}/advanced/plan", json={
        "session_id": d["session_id"], **{k: chi[k] for k in
                                          ("method", "column_roles", "params", "sampling", "question", "tells", "derive")},
    }).json()
    assert plan["dataset_id"] != d["dataset_id"]  # a stored, hashed derived table
    run = client.post(f"/plan/{plan['plan']['plan_id']}/confirm", json={"candidate_rank": 1}).json()
    assert run["method"] == "chi_square" and run["status"] in ("success", "warning")
    assert run["session_id"] == d["session_id"]


def test_plan_is_validated_and_scoped_to_session(tmp_path):
    client = app(tmp_path)
    d = client.post("/demo/students").json()
    body = {"session_id": "other", "method": "welch_t",
            "column_roles": {"value": "score", "group": "class_time"},
            "question": "q?"}
    assert client.post(f"/datasets/{d['dataset_id']}/advanced/plan", json=body).status_code == 404
    bad = {**body, "session_id": d["session_id"], "column_roles": {"value": "student_id", "group": "class_time"}}
    res = client.post(f"/datasets/{d['dataset_id']}/advanced/plan", json=bad)
    assert res.status_code == 422 and "student_id must be numeric" in res.text
    assert client.post(f"/datasets/{d['dataset_id']}/advanced/plan",
                       json={**body, "session_id": d["session_id"], "method": "nope"}).status_code == 422


def test_suggest_unknown_dataset_is_404(tmp_path):
    assert app(tmp_path).post("/datasets/nope/advanced/suggest", json={}).status_code == 404


def test_public_demo_guard_allows_advanced_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    client = app(tmp_path)
    d = client.post("/demo/students")
    assert d.status_code == 200, d.text
    ds = d.json()["dataset_id"]
    assert client.post(f"/datasets/{ds}/advanced/suggest", json={}).status_code == 200


def ask(client, dataset, question):
    res = client.post(f"/datasets/{dataset['dataset_id']}/answer", json={"question": question})
    assert res.status_code == 200, res.text
    return res.json()


def test_answer_order_and_history(tmp_path):
    client = app(tmp_path)
    d = client.post("/demo/students").json()
    a = ask(client, d, advanced.DEMO["question"])
    assert a["suggestion"]["method"] == "welch_t"
    assert a["suggestion"]["column_roles"]["group"] == "class_time"
    assert "Afternoon classes scored" in a["headline"]
    assert a["result"]["design"]["confirmed"]
    b = ask(client, d, "Do morning classes score higher than afternoon classes?")
    assert b["result"]["design"]["groups"][0]["label"] == "morning"
    assert client.get(f"/sessions/{d['session_id']}/integrity").json()["session_test_count"] == 1  # reversing groups tests the same hypothesis
    assert a["result"]["id"] in client.get(f"/sessions/{d['session_id']}/history").text


def test_calendar_and_subset(tmp_path):
    client = app(tmp_path)
    df = fx_like()
    d = client.post("/datasets", files={"file": ("fx.csv", df.to_csv(index=False))}).json()
    options = client.post(f"/datasets/{d['dataset_id']}/advanced/suggest", json={}).json()
    cols = {c["name"]: c["why"] for c in options["columns"] if c.get("derived")}
    assert set(cols) == {"weekday", "month", "season", "weekend"}
    assert "Northern Hemisphere" in cols["season"]
    a = ask(client, d, "Has the euro been stronger on Mondays than Fridays over the last 3 years?")
    assert a["suggestion"]["method"] in METHODS
    assert "optimistic" in " ".join(a["caveats"])
    assert [g["label"] for g in a["result"]["design"]["groups"]] == ["Monday", "Friday"]
    days = pd.to_datetime(df.date).dt.day_of_week
    assert a["result"]["data_issues"]["n_used"] == int(days.isin([0, 4]).sum())
    assert options["n"] == len(df)


def test_missing_and_no_invented_method(tmp_path, monkeypatch):
    client = app(tmp_path)
    d = client.post("/demo/students").json()
    a = ask(client, d, "Does sleep predict score? Use fantasy_test.")
    assert a["status"] == "missing" and a["result"] is None
    monkeypatch.setattr(advanced.answer, "suggest", lambda *a, **k: {"suggestions": []})
    assert ask(client, d, advanced.DEMO["question"])["status"] == "missing"


def test_saturday_answer(tmp_path):
    client = app(tmp_path)
    d = client.post("/datasets", files={"file": ("talk.csv", talk_time().to_csv(index=False))}).json()
    a = ask(client, d, "What's the chance we talk more than 300 tomorrow, it's Saturday?")
    assert "1 in 7" in a["headline"]
    assert "Saturday has n=1" in a["caveats"][0]


def test_relative_fx_period():
    from sources.select import fast_path
    selected = fast_path("Has the euro been stronger on Mondays than Fridays over the last 3 years?")
    assert selected.entry_id == "fx-frankfurter"
    assert selected.params["end"].year - selected.params["start"].year == 3


def test_calendar_values_and_collisions():
    from advanced.calendar import calendar_columns
    df = pd.DataFrame({"date": ["2024-02-03", "2024-03-04", "2024-07-01", "2024-09-01"],
                       "weekday": ["original"] * 4})
    data, derived = calendar_columns(df)
    assert data.weekday.tolist() == ["original"] * 4
    assert data.date_weekday.tolist()[:2] == ["Saturday", "Monday"]
    assert data.month.tolist()[:2] == ["February", "March"]
    assert data.weekend.tolist()[:2] == ["Weekend", "Weekday"]
    assert data.season.tolist() == ["Winter", "Spring", "Summer", "Autumn"]
    assert "season" in derived and "season" not in df


def test_non_calendar_pair_and_absent_weekday(tmp_path):
    client = app(tmp_path)
    df = pd.DataFrame({"team": list("AAABBBCCC"), "points": [4, 6, 5, 1, 3, 2, 100, 101, 102]})
    d = client.post("/datasets", files={"file": ("teams.csv", df.to_csv(index=False))}).json()
    a = ask(client, d, "Compare points for B vs A")
    assert a["result"]["data_issues"]["n_used"] == 6
    assert a["result"]["design"]["groups"][0]["label"] == "B"
    a = ask(client, d, "Were points higher on Monday than Friday?")
    assert a["status"] == "missing" and "weekday" in a["headline"]


def test_unit_converted_saturday_and_named_numeric_pair():
    from advanced.answer import choose
    selection = choose(talk_time(), {"talk_time_min": "min"},
                       "what's the chance we talk more than 5 hours tomorrow, it's Saturday?", "h")
    assert selection["suggestion"]["params"]["threshold"] == 300
    selection = choose(students(), advanced.DEMO["units"], "Are study hours related to score?", "h")
    assert selection["suggestion"]["method"] == "pearson"
