"""Follow-ups (text → one validated change on the same data), the currency
leaderboard math, and the default view per data shape. No network; the model
is a scripted fake or absent."""
import json
import math
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import advanced
from advanced import followup, views
from api import create_app
from llm.client import ProviderError
from sources import ranking
from sources.select import fast_path


def no_net(url):
    raise AssertionError(f"network call attempted: {url}")


class Boom:
    def complete(self, messages, max_tokens=None):
        raise AssertionError("the rules path must not call the model")


class Down:
    def complete(self, messages, max_tokens=None):
        raise ProviderError("provider down")


class Script:
    """Returns one fixed JSON change and records what the model was shown."""

    def __init__(self, reply):
        self.reply = reply
        self.seen = None

    def complete(self, messages, max_tokens=None):
        self.seen = json.loads(messages[-1]["content"])
        return json.dumps(self.reply)


def client_for(tmp_path, llm=None, http=no_net):
    return TestClient(create_app(tmp_path / "fu.sqlite3", llm_client=llm or Boom(), http_client=http))


def upload(client, df, name="t.csv"):
    res = client.post("/datasets", files={"file": (name, df.to_csv(index=False))})
    assert res.status_code == 200, res.text
    return res.json()


def talk_time():
    return pd.DataFrame({
        "day": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
        "talk_time_min": [120.0, 90.0, 240.0, 420.0, 30.0, 10.0, 0.0],
    })


SATURDAY = "chance we talk more than 5 hours tomorrow, it's Saturday?"


def followup_call(client, ds, question, text):
    res = client.post(f"/datasets/{ds}/followup", json={"question": question, "followup": text})
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------------------
# Ranking math
# ---------------------------------------------------------------------------


def synthetic_rates(days=400, end=date(2026, 12, 17)):
    """Units per 1 USD. AAA strengthens 25% (2.0 → 1.6), BBB is flat,
    CCC weakens 20% (1.0 → 1.25), all linearly in time; weekdays only."""
    out = {}
    for i in range(days, -1, -1):
        d = end - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        f = (days - i) / days
        out[d.isoformat()] = {"AAA": 2.0 - 0.4 * f, "BBB": 1.0, "CCC": 1.0 + 0.25 * f, "USD": 1.0}
    return out


def test_rank_rates_change_volatility_and_window_start():
    rates = synthetic_rates()
    rows = pd.DataFrame(ranking.rank_rates(rates, "USD"), columns=ranking.COLUMNS)
    assert set(rows.window) == {"1 month", "6 months", "1 year"}
    assert "USD" not in set(rows.currency)  # the base is never ranked against itself
    year = rows[rows.window == "1 year"].set_index("currency")
    assert list(year.sort_values("rank").index) == ["AAA", "BBB", "CCC"]
    # Window starts on the last published day on or before 2025-12-17.
    start = year.loc["AAA", "start_date"]
    assert start <= "2025-12-17" and date.fromisoformat(start).weekday() < 5
    assert date.fromisoformat("2025-12-17") - date.fromisoformat(start) < timedelta(days=4)
    # change = start_rate / end_rate - 1, exactly.
    for code in ("AAA", "CCC"):
        r = year.loc[code]
        assert r.change_pct == pytest.approx((r.start_rate / r.end_rate - 1) * 100, abs=1e-3)
    assert year.loc["BBB", "change_pct"] == 0 and year.loc["BBB", "volatility_pct"] == 0
    # Volatility = sample std of daily log changes × sqrt(252) × 100.
    days = sorted(d for d in rates if year.loc["CCC", "start_date"] <= d <= year.loc["CCC", "end_date"])
    values = [rates[d]["CCC"] for d in days]
    moves = [math.log(a / b) for a, b in zip(values[:-1], values[1:])]
    mean = sum(moves) / len(moves)
    expected = math.sqrt(sum((m - mean) ** 2 for m in moves) / (len(moves) - 1)) * math.sqrt(252) * 100
    assert year.loc["CCC", "volatility_pct"] == pytest.approx(expected, rel=1e-3)
    assert year.loc["CCC", "days"] == len(days)


def test_ranking_skips_currencies_missing_at_either_end():
    rates = synthetic_rates(60)
    first = min(rates)
    del rates[first]["CCC"]
    rows = pd.DataFrame(ranking.rank_rates(rates, "USD"), columns=ranking.COLUMNS)
    assert "CCC" in set(rows[rows.window == "1 month"].currency)
    assert set(rows.window) == {"1 month"}  # 60 days cannot cover 6 months


def test_window_from_question():
    assert ranking.window_from("Which currency is doing well right now?") == "1 month"
    assert ranking.window_from("best currency over the past 6 months") == "6 months"
    assert ranking.window_from("strongest currency this year") == "1 year"


def test_routing_ranks_only_open_currency_questions():
    hit = fast_path("Which currency is doing well right now?")
    assert hit.entry_id == "fx-ranking" and hit.params == {"base": "USD"}
    assert fast_path("Which currency has been strongest against the EUR?").params == {"base": "EUR"}
    assert fast_path("EUR vs USD exchange rate over the past year").entry_id == "fx-frankfurter"
    assert fast_path("Which is better between the Chinese euro and American dollar right now to buy?") is None


def test_leaderboard_end_to_end_through_catalogue_and_answer(tmp_path):
    rates = synthetic_rates()
    seen = []

    def http(url):
        seen.append(url)
        return 200, {"base": "USD", "rates": rates}

    client = client_for(tmp_path, http=http)
    res = client.post("/catalogue/fetch", json={"entry_id": "fx-ranking", "params": {"base": "usd"}})
    assert res.status_code == 200, res.text
    body = res.json()
    assert "from=USD" in seen[0] and len(seen) == 1
    a = client.post(f"/datasets/{body['dataset_id']}/answer",
                    json={"question": "Which currency is doing well right now?"}).json()
    assert a["status"] == "answered" and a["view"] == "leaderboard"
    assert a["leaderboard"]["window"] == "1 month"
    assert a["leaderboard"]["windows"] == ["1 month", "6 months", "1 year"]
    assert a["headline"].startswith("Over the past month, the AAA (AAA) did best against the US dollar")
    assert "Not financial advice" in a["caveats"][0]
    top = a["leaderboard"]["rows"]["1 year"][0]
    # The 1-year window starts ~35 days into the linear path: 2.0 - 0.4*35/400 = 1.965 → 1.6.
    assert top["currency"] == "AAA" and top["change_pct"] == pytest.approx((1.965 / 1.6 - 1) * 100, abs=0.2)
    view = client.post(f"/datasets/{body['dataset_id']}/view", json={}).json()
    assert view["view"] == "leaderboard" and view["shape"] == "rankings"


# ---------------------------------------------------------------------------
# Follow-ups: rules first, validated against the real columns and values
# ---------------------------------------------------------------------------


def test_only_weekdays_on_talk_time_reruns_the_answer(tmp_path):
    client = client_for(tmp_path)  # Boom: the rules path never calls the model
    d = upload(client, talk_time())
    client.app.state.store.set_units(d["dataset_id"], {"talk_time_min": "min"})  # as /text confirm does
    a = followup_call(client, d["dataset_id"], SATURDAY, "only weekdays")
    f = a["followup"]
    assert f["source"] == "rules"
    assert f["change"]["keep"] == ["monday", "tuesday", "wednesday", "thursday", "friday"]
    assert f["label"].endswith("(5 of 7 rows)")
    assert f["dataset_id"] != d["dataset_id"]
    assert "saturday" not in f["question"].lower()
    assert a["status"] == "answered"
    assert a["headline"].startswith("1 in 5 recorded observations had more than 5 hours")
    assert a["caveats"][0].startswith("Saturday is outside your follow-up")
    # Same session: the follow-up's run is in the session's history.
    hist = client.get(f"/sessions/{d['session_id']}/history").json()
    assert any(r.get("id") == a["result"]["id"] for r in hist)


def test_without_and_weekend_rules(tmp_path):
    client = client_for(tmp_path)
    d = upload(client, talk_time())
    a = followup_call(client, d["dataset_id"], "What's the average talk time?", "without Thursday")
    assert a["followup"]["change"]["drop"] == ["thursday"]
    assert "(6 of 7 rows)" in a["followup"]["label"]
    a = followup_call(client, d["dataset_id"], "What's the average talk time?", "only weekends")
    assert a["followup"]["change"]["keep"] == ["saturday", "sunday"]


def test_rules_need_a_weekday_or_date_column():
    df = pd.DataFrame({"team": list("AABB"), "points": [1, 2, 3, 4]})
    data, cols = df, advanced.describe_columns(df, {}, {})
    with pytest.raises(followup.Missing, match="no date or day of the week"):
        followup.rules("only weekends", data, cols)


def test_model_change_is_validated_against_real_values(tmp_path):
    df = pd.DataFrame({"region": ["Europe", "Europe", "Americas", "Americas", "Africa", "Africa"] * 2,
                       "spice": [1, 2, 3, 4, 5, 1] * 2, "rating": [4.0, 3.5, 4.2, 3.9, 4.8, 3.1] * 2})
    # A region value the data does not have → what's missing, not a guess.
    llm = Script({"kind": "filter", "column": "region", "keep": ["Asia"], "why": "only Asia"})
    client = client_for(tmp_path, llm=llm)
    d = upload(client, df)
    a = followup_call(client, d["dataset_id"], "Average rating by region?", "only in that continent over there")
    assert a["status"] == "missing" and a["result"] is None
    assert "no rows where region is Asia" in a["headline"] and "Europe" in a["headline"]
    assert {c["name"] for c in llm.seen["columns"]} >= {"region", "spice", "rating"}
    assert "Europe" in next(c for c in llm.seen["columns"] if c["name"] == "region")["values"]


def test_model_numeric_filter_and_missing_column(tmp_path):
    df = pd.DataFrame({"dish": [f"d{i}" for i in range(12)], "spice": [1, 2, 3, 4, 5, 1] * 2,
                       "kind": ["stew", "curry"] * 6, "minutes": [30, 45, 50, 20, 60, 35] * 2})
    llm = Script({"kind": "filter", "column": "spice", "op": "<=", "value": 2, "why": "mild dishes"})
    client = client_for(tmp_path, llm=llm)
    d = upload(client, df)
    a = followup_call(client, d["dataset_id"], "Do curry dishes take more minutes than stew dishes?", "not too spicy")
    assert a["followup"]["source"] == "model"
    assert a["followup"]["change"]["op"] == "<=" and "spice <= 2" in a["followup"]["label"]
    assert a["status"] == "answered"
    assert a["result"]["data_issues"]["n_used"] == 6
    llm.reply = {"kind": "missing", "needs": "defensive statistics", "why": "no defense columns"}
    a = followup_call(client, d["dataset_id"], "Do curry dishes take more minutes than stew dishes?", "how about defensively?")
    assert a["status"] == "missing"
    assert "has no defensive statistics" in a["headline"] and "Columns here:" in a["headline"]
    llm.reply = {"kind": "measure", "column": "calories"}
    a = followup_call(client, d["dataset_id"], "Do curry dishes take more minutes than stew dishes?", "what about energy?")
    assert a["status"] == "missing" and "no column called “calories”" in a["headline"]


def test_no_model_is_an_honest_missing_card(tmp_path):
    client = client_for(tmp_path, llm=Down())
    d = upload(client, talk_time())
    a = followup_call(client, d["dataset_id"], SATURDAY, "how about when it rains?")
    assert a["status"] == "missing" and "language model" in a["headline"]


def test_measure_and_group_changes_on_the_demo(tmp_path):
    client = client_for(tmp_path)
    d = client.post("/demo/students").json()
    a = followup_call(client, d["dataset_id"], advanced.DEMO["question"], "what about study hours?")
    assert a["followup"]["change"] == {**a["followup"]["change"], "kind": "measure", "column": "study_hours"}
    assert a["suggestion"]["column_roles"]["value"] == "study_hours"
    assert a["followup"]["dataset_id"] == d["dataset_id"]  # no rows changed, same dataset
    a = followup_call(client, d["dataset_id"], advanced.DEMO["question"], "by cohort instead")
    assert a["followup"]["change"]["kind"] == "group"
    assert a["suggestion"]["column_roles"]["group"] == "cohort"
    a = followup_call(client, d["dataset_id"], advanced.DEMO["question"], "only 2024")
    assert a["followup"]["change"] == {**a["followup"]["change"], "column": "cohort", "keep": ["2024"]}


def test_chained_adjustments_preserve_selected_measure_and_group(tmp_path):
    client = client_for(tmp_path)
    d = client.post("/demo/students").json()
    state = {"dataset_id": d["dataset_id"], "question": d["question"]}

    def step(change):
        res = client.post(f"/datasets/{state['dataset_id']}/followup", json={
            "question": state["question"], "followup": "Direct control", "change": change,
            "selection": state.get("selection"),
        })
        assert res.status_code == 200, res.text
        return res.json()

    a = step({"kind": "measure", "column": "study_hours"})
    assert a["status"] == "answered"
    state.update(a["followup"])
    filtered = step({"kind": "filter", "column": "cohort", "keep": ["2024"]})
    assert filtered["status"] == "answered"
    assert filtered["suggestion"]["column_roles"]["value"] == "study_hours"
    assert filtered["result"]["data_issues"]["n_used"] == 62
    assert filtered["followup"]["selection"]["value_column"] == "study_hours"

    # Start the second branch from the original rows and keep both choices.
    grouped = step({"kind": "group", "column": "cohort"})
    assert grouped["status"] == "answered"
    assert grouped["suggestion"]["column_roles"]["value"] == "study_hours"
    assert grouped["suggestion"]["column_roles"]["group"] == "cohort"
    state.update(grouped["followup"])
    invalid = step({"kind": "filter", "column": "cohort", "keep": ["2024"]})
    assert invalid["status"] == "missing"
    assert "group column “cohort”" in invalid["headline"]
    assert invalid["followup"]["dataset_id"] == state["dataset_id"]


def test_followup_that_changes_nothing_or_everything(tmp_path):
    client = client_for(tmp_path)
    d = upload(client, talk_time())
    a = followup_call(client, d["dataset_id"], SATURDAY, "without Saturday and Sunday and Monday and Tuesday "
                      "and Wednesday and Thursday and Friday")
    assert a["status"] == "missing" and "No rows are left" in a["headline"]


# ---------------------------------------------------------------------------
# Default view per shape
# ---------------------------------------------------------------------------


def test_views_per_shape():
    line = views.default_view(talk_time(), {"talk_time_min": "min"}, "how much did we talk over the week?")
    assert line["view"] == "line" and [p["t"] for p in line["points"]][:2] == ["monday", "tuesday"]
    assert line["points"][3]["y"] == 420
    students = pd.read_csv(advanced.DEMO_FILE)
    h2h = views.default_view(students, advanced.DEMO["units"], advanced.DEMO["question"])
    assert h2h["view"] == "head_to_head" and h2h["group"] == "class_time"
    score = next(r for r in h2h["rows"] if r["measure"] == "score")
    morning = next(s for s in score["sides"] if s["label"] == "morning")
    assert morning["mean"] == pytest.approx(students[students.class_time == "morning"].score.mean())
    counts = pd.DataFrame({"city": ["Rome", "Oslo", "Lima"], "visits": [30, 120, 5]})
    bars = views.default_view(counts, {})
    assert bars["view"] == "bars" and [b["label"] for b in bars["bars"]] == ["Oslo", "Rome", "Lima"]
    ev = pd.DataFrame({"weather": ["rain", "sun"] * 10, "late": [1, 0, 1, 1, 0, 0, 1, 0, 0, 0] * 2})
    out = views.default_view(ev, {}, "how often is the bus late?")
    assert out["view"] == "events" and out["k"] == 8 and out["n"] == 20
    rain = next(lv for lv in out["conditions"][0]["levels"] if lv["label"] == "rain")
    assert rain["rate"] == pytest.approx(ev[ev.weather == "rain"].late.mean())
    assert out["ci"][0] < 0.4 < out["ci"][1]
    talk = views.default_view(talk_time(), {"talk_time_min": "min"}, SATURDAY)
    assert talk["view"] == "events" and talk["event"] == "talk time more than 5 hours"
    assert (talk["k"], talk["n"]) == (1, 7)
    assert all(c["column"] != "day" for c in talk["conditions"])  # one row per day says nothing
    forced = views.default_view(ev, {}, None, view="bars")
    assert forced["view"] == "bars" and forced["bars"][0]["count"] == 10
    assert views.default_view(ev, {}, None, view="line")["view"] == "none"


def test_view_route_and_public_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    client = client_for(tmp_path)
    d = client.post("/demo/students").json()
    assert client.post(f"/datasets/{d['dataset_id']}/view", json={}).status_code == 200
    assert client.post(f"/datasets/{d['dataset_id']}/followup",
                       json={"question": "Average score?", "followup": "only 2024"}).status_code == 200


def test_adjust_controls_use_real_values_without_model(tmp_path):
    client = client_for(tmp_path)
    ds = upload(client, talk_time())["dataset_id"]
    opts = client.get(f"/datasets/{ds}/adjust")
    assert opts.status_code == 200
    by = {c["name"]: c for c in opts.json()["columns"]}
    assert "monday" in by["day"]["values"]
    assert by["talk_time_min"]["can_measure"]
    res = client.post(f"/datasets/{ds}/followup", json={
        "question": SATURDAY, "followup": "Keep day: monday",
        "change": {"kind": "filter", "column": "day", "keep": ["monday"]},
    })
    assert res.status_code == 200
    assert res.json()["followup"]["source"] == "control"
    assert res.json()["followup"]["dataset_id"] != ds
    bad = client.post(f"/datasets/{ds}/followup", json={
        "question": SATURDAY, "followup": "Keep unknown",
        "change": {"kind": "filter", "column": "day", "keep": ["MONDAY"]},
    })
    assert bad.status_code == 200
    assert bad.json()["status"] == "missing"
