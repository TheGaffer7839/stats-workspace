import json

import pytest
from fastapi.testclient import TestClient

from api import create_app
from textdata.units import read, resolve, threshold_from_question

TEXT = (
    "monday 2 hours, tuesday 1h30, wednesday 4 hours, thursday 7 hours, "
    "friday 30 min, saturday 10 min, sunday nothing"
)
CELLS = ["2 hours", "1h30", "4 hours", "7 hours", "30 min", "10 min", "nothing"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Fake:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, messages, max_tokens=None):
        self.calls.append(messages)
        r = self.responses.pop(0)
        return r if isinstance(r, str) else json.dumps(r)


def extraction(days=DAYS, cells=CELLS, name="time"):
    return {
        "columns": [
            {"name": "day", "kind": "category"},
            {"name": name, "kind": "quantity"},
        ],
        "rows": [{"day": d, name: c} for d, c in zip(days, cells)],
    }


@pytest.fixture
def client_for(tmp_path):
    def make(*responses):
        fake = Fake(*responses)
        client = TestClient(create_app(tmp_path / "db.sqlite", llm_client=fake))
        return client, fake

    return make


def test_resolve_converts_durations_to_one_unit():
    values, unit, conversions, issues = resolve(CELLS)
    assert unit == "min"
    assert values == [120, 90, 240, 420, 30, 10, 0]
    texts = [c["text"] for c in conversions]
    assert "1h30 → 90 min" in texts and "nothing → 0 min" in texts
    assert issues == []


@pytest.mark.parametrize(
    "cell,seconds",
    [("half an hour", 1800), ("an hour and a half", 5400),
     ("two and a half hours", 9000), ("1h30m", 5400), ("45 sec", 45)],
)
def test_read_durations(cell, seconds):
    r = read(cell)
    assert r.kind == "time" and r.value == seconds


@pytest.mark.parametrize("cell", ["1:30", "2 horus", "1,500 min", "lots", "2 hours 5 kg"])
def test_read_flags_instead_of_guessing(cell):
    assert read(cell).kind == "flag"


def test_mixed_units_and_bare_numbers_are_flagged():
    values, unit, _, issues = resolve(["2 hours", "90", "3 kg", "2 horus"])
    assert unit == "h" and values == [2, None, None, None]
    reasons = " ".join(i["reason"] for i in issues)
    assert "no time unit" in reasons and "did you mean 'hours'" in reasons


def test_threshold_from_question():
    q = "What is the probability of us speaking more than five hours tomorrow? Tomorrow is Saturday."
    assert threshold_from_question(q, "min") == (300, "above", "more than five hours")
    assert threshold_from_question("chance under 2h30", "min")[:2] == (150, "below")
    assert threshold_from_question("chance over 300", "min") is None  # no unit: not guessed
    assert threshold_from_question("chance over 300", None)[0] == 300


def test_preview_then_confirm_behaves_like_csv(client_for):
    client, fake = client_for(extraction())
    with client:
        p = client.post("/datasets/from-text", json={"text": TEXT})
        assert p.status_code == 200, p.text
        preview = p.json()
        assert preview["status"] == "ok"
        assert [c["name"] for c in preview["columns"]] == ["day", "time_min"]
        assert [r["time_min"] for r in preview["rows"]] == [120, 90, 240, 420, 30, 10, 0]
        texts = [c["text"] for c in preview["conversions"]]
        assert "1h30 → 90 min" in texts and "nothing → 0 min" in texts
        # The model only ever saw the text.
        assert json.loads(fake.calls[0][1]["content"]) == {"text": TEXT}
        c = client.post(f"/datasets/from-text/{preview['preview_id']}/confirm")
        assert c.status_code == 200, c.text
        ds = c.json()
        assert ds["units"] == {"time_min": "min"} and ds["profile"]["n"] == 7
        again = client.post(f"/datasets/from-text/{preview['preview_id']}/confirm").json()
        assert again["dataset_id"] == ds["dataset_id"] and again["created"] is False
        run = client.post(
            "/runs",
            json={
                "dataset_id": ds["dataset_id"],
                "question": "average?",
                "method": "describe",
                "design": {"sampling": "repeated", "confirmed": True,
                           "variables": [{"name": "time_min", "role": "value"}]},
                "params": {},
            },
        ).json()
        assert next(s for s in run["stats"] if s["name"] == "mean")["value"] == 130


def test_invented_values_are_removed(client_for):
    cells = CELLS[:-1] + ["45 min"]  # "45 min" is not in the text
    client, _ = client_for(extraction(cells=cells))
    with client:
        preview = client.post("/datasets/from-text", json={"text": TEXT}).json()
    assert preview["rows"][-1]["time_min"] is None
    assert preview["status"] == "needs_review"
    assert any("not in your text" in i["reason"] for i in preview["issues"])


def test_numbers_left_out_by_the_model_are_reported(client_for):
    ex = extraction(days=DAYS[:6], cells=CELLS[:6])
    client, _ = client_for(ex)
    with client:
        preview = client.post(
            "/datasets/from-text", json={"text": TEXT + ", monday again 12 min"}
        ).json()
    assert any(i.get("raw") == "12" for i in preview["issues"])


def test_text_without_numbers_cannot_be_confirmed(client_for):
    client, _ = client_for({"columns": [], "rows": []})
    with client:
        preview = client.post(
            "/datasets/from-text", json={"text": "we had a lovely week together"}
        ).json()
        assert preview["status"] == "unreadable"
        r = client.post(f"/datasets/from-text/{preview['preview_id']}/confirm")
        assert r.status_code == 422


def test_unknown_session_and_preview(client_for):
    client, _ = client_for()
    with client:
        assert client.post(
            "/datasets/from-text", json={"text": TEXT, "session_id": "nope"}
        ).status_code == 404
        assert client.post("/datasets/from-text/nope/confirm").status_code == 404


# ---------------------------------------------------------------------------
# Deterministic table reading: clean tables never touch the model, so they
# work in the keyless public demo (and never cost a token).
# ---------------------------------------------------------------------------

CSV_TEXT = "month, price\nJuly, 7.99\nAugust, 9.49\nSeptember, 8.99"


def test_clean_csv_reads_without_the_model(client_for):
    client, fake = client_for({"columns": [], "rows": []})
    with client:
        p = client.post("/datasets/from-text", json={"text": CSV_TEXT})
    assert p.status_code == 200
    preview = p.json()
    assert fake.calls == []  # the model was never consulted
    assert preview["status"] == "ok"
    assert [c["name"] for c in preview["columns"]] == ["month", "price"]
    assert [c["kind"] for c in preview["columns"]] == ["category", "quantity"]
    assert preview["rows"][0] == {"month": "July", "price": 7.99}


def test_tab_and_semicolon_tables_are_read(client_for):
    client, fake = client_for()
    with client:
        p = client.post("/datasets/from-text", json={"text": "day\tmin\nmon\t120\ntue\t90\nwed\t240"})
        assert p.json()["status"] == "ok"
        p2 = client.post("/datasets/from-text", json={"text": "a;b\n1;2\n3;4\n5;6"})
        assert p2.json()["status"] == "ok"
    assert fake.calls == []


def test_headerless_table_guesses_column_names(client_for):
    client, fake = client_for({"columns": [], "rows": []})
    with client:
        p = client.post(
            "/datasets/from-text",
            json={"text": "2024, 12, 7.50\n2025, 5, 8.10\n2026, 1, 7.99"},
        )
        assert fake.calls == []
        preview = p.json()
        assert preview["status"] == "ok"
        assert [c["name"] for c in preview["columns"]] == [
            "column_1", "column_2", "column_3",
        ]
        assert all(c["kind"] == "quantity" for c in preview["columns"])


def test_ragged_rows_go_to_the_model(client_for):
    client, fake = client_for({"columns": [], "rows": []})
    with client:
        r = client.post("/datasets/from-text", json={"text": "a,b\n1,2\n3,4,5\n6,7"})
        assert r.json()["status"] == "unreadable"
    assert len(fake.calls) == 1  # not a clean table: the model was asked


def test_single_column_or_no_delimiter_needs_the_model(client_for):
    client, fake = client_for({"columns": [], "rows": []}, {"columns": [], "rows": []})
    with client:
        r1 = client.post("/datasets/from-text", json={"text": "a\n1\n2\n3"})
        r2 = client.post(
            "/datasets/from-text",
            json={"text": ("monday 2 hours, tuesday 1h30, wednesday 4 hours, "
                           "thursday 7 hours, friday 30 min")},
        )
        assert r1.status_code == 200 and r1.json()["status"] == "unreadable"
        assert r2.status_code == 200 and r2.json()["status"] == "unreadable"
    assert len(fake.calls) == 2


def test_non_numeric_rows_are_still_a_table(client_for):
    client, fake = client_for({"columns": [], "rows": []})
    with client:
        p = client.post(
            "/datasets/from-text",
            json={"text": "plan, price, per\nBasic, 4.99, month\nPro, 9.99, month\nTeam, 24, month"},
        )
        assert fake.calls == []
        preview = p.json()
        assert preview["status"] == "ok"
        kinds = {c["name"]: c["kind"] for c in preview["columns"]}
        assert kinds == {"plan": "category", "price": "quantity", "per": "category"}


def test_planner_adds_probability_methods_and_saturday_question(client_for):
    plan = {
        "plan_id": "x", "question": "x", "interpretation": "Average and chance.",
        "candidates": [{"method": "describe", "rank": 1, "params": {},
                        "column_roles": {"value": "time_min"}, "why": "Average."}],
        "proposed_design": {"sampling": "repeated", "reasoning": "Days of one couple."},
        "clarifying_questions": [], "assumptions_to_state": [],
    }
    client, _ = client_for(extraction(), plan)
    q = ("What is the average time we speak and what is the probability of us "
         "speaking more than five hours tomorrow? Tomorrow is Saturday.")
    with client:
        preview = client.post("/datasets/from-text", json={"text": TEXT}).json()
        ds = client.post(f"/datasets/from-text/{preview['preview_id']}/confirm").json()
        r = client.post("/plan", json={"session_id": ds["session_id"],
                                       "dataset_id": ds["dataset_id"], "question": q})
        assert r.status_code == 200, r.text
        p = r.json()
        methods = [c["method"] for c in p["candidates"]]
        assert methods == ["describe", "empirical_threshold",
                           "conditional_probability", "distribution_tail"]
        cond = p["candidates"][2]
        assert cond["params"] == {"threshold": 300, "direction": "above",
                                  "condition_value": "saturday"}
        scope = next(c for c in p["clarifying_questions"] if c["id"] == "condition_scope")
        assert "n=1" in scope["text"]
        res = client.post(f"/plan/{p['plan_id']}/confirm", json={"candidate_rank": 3}).json()
        assert res["status"] == "warning"
        assert any("saturday has n=1" in a["detail"] for a in res["assumptions"])


def test_planner_pins_named_level_on_model_conditional_candidate(client_for):
    plan = {
        "plan_id": "x", "question": "x", "interpretation": "Chance.",
        "candidates": [{"method": "conditional_probability", "rank": 1,
                        "params": {"threshold": 1, "direction": "above"},
                        "column_roles": {"value": "time_min", "condition": "day"},
                        "why": "Per day."}],
        "proposed_design": {"sampling": "repeated", "reasoning": "Days."},
        "clarifying_questions": [], "assumptions_to_state": [],
    }
    client, _ = client_for(extraction(), plan)
    with client:
        preview = client.post("/datasets/from-text", json={"text": TEXT}).json()
        ds = client.post(f"/datasets/from-text/{preview['preview_id']}/confirm").json()
        p = client.post("/plan", json={
            "session_id": ds["session_id"], "dataset_id": ds["dataset_id"],
            "question": "What is the chance of more than five hours on Saturday?",
        }).json()
    assert p["candidates"][0]["params"] == {
        "threshold": 300, "direction": "above", "condition_value": "saturday"}
