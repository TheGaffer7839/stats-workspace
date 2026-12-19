"""Budget gate and post-parser tests: offline, no network."""
from __future__ import annotations

import time

import pytest

from evidence.monid import MonidError
from pulse.monid_budget import BudgetExceeded, BudgetMonid, receipt_cost_usd, worst_case_price
from pulse.posts import scrapecreators_post, sft_post, twitterdata_post

FREE = {"type": "PER_CALL", "amount": {"value": 0, "currency": "USD"}}
PAID = {"type": "PER_CALL", "amount": {"value": 0.00015, "currency": "USD"}}


class FakeClient:
    def __init__(self, price=FREE, output=None, status="COMPLETED", where="body",
                 receipt_usd=None):
        self.price = price
        self.output = output if output is not None else {"ok": True}
        self.status = status
        self.where = where
        self.receipt_usd = receipt_usd  # None -> derive from the price
        self.runs: list[dict] = []

    def _receipt(self):
        cost_usd = self.receipt_usd
        if cost_usd is None:
            amount = (self.price or {}).get("amount", {}).get("value", 0)
            cost_usd = 0.0 if amount == 0 else float(amount)
        return {"cost": {"value": cost_usd, "currency": "USD"},
                "billing": {"reportedCost": {"value": int(round(cost_usd * 1e6)),
                                             "currency": "USD", "unit": "MICRO_DOLLAR"}}}

    def request(self, path, payload):
        if path == "/v1/inspect":
            return {"price": self.price, "input": {self.where: {"q": {}}}}
        if path == "/v1/run":
            self.runs.append(payload)
            return {"status": self.status, "runId": "r1",
                    "providerResponse": {"httpStatus": 200},
                    "output": self.output, **self._receipt()}
        raise AssertionError(path)


def make(cap=0.10, **kwargs):
    client = FakeClient(**kwargs)
    log_lines = []
    budget = BudgetMonid(client=client,
                         log=lambda step, detail, outcome: log_lines.append(f"{step} {detail} {outcome}"),
                         cap=cap)
    budget.MIN_GAP = 0  # no sleeping in tests
    return budget, client, log_lines


# ------------------------------------------------------------ cost parsing

def test_receipt_micro_dollar_unit():
    assert receipt_cost_usd({"billing": {"reportedCost": {"value": 150, "unit": "MICRO_DOLLAR"}}}) == pytest.approx(0.00015)


def test_receipt_plain_usd_and_fallbacks():
    assert receipt_cost_usd({"billing": {"reportedCost": {"value": 0.000556, "unit": "USD"}}}) == pytest.approx(0.000556)
    assert receipt_cost_usd({"cost": {"value": 0.00188}}) == pytest.approx(0.00188)
    assert receipt_cost_usd({}) == 0.0


def test_worst_case_price_takes_matrix_max():
    assert worst_case_price(FREE) == 0.0
    assert worst_case_price(PAID) == pytest.approx(0.00015)
    matrix = {"type": "PER_UNIT_MATRIX", "amount": {"value": 0.00012},
              "variants": [{"price": {"amount": {"value": 0.00012}}},
                           {"price": {"amount": {"value": 0.004}}},
                           {"price": {"amount": {"value": 0.002}}}]}
    assert worst_case_price(matrix) == pytest.approx(0.004)


# ------------------------------------------------------------- budget gate

def test_free_call_always_runs():
    budget, client, log_lines = make(price=FREE, cap=0.0)
    out = budget.run("sft", "/free/x/search", {"query": "x"})
    assert out == {"ok": True}
    assert len(client.runs) == 1
    assert budget.spent == 0.0


def test_paid_call_refused_before_it_happens_when_over_cap():
    budget, client, log_lines = make(price=PAID, cap=0.0001)
    budget.spent = 0.00005  # not enough left for a $0.00015 call
    with pytest.raises(BudgetExceeded):
        budget.run("litescrape", "/google/trends", {"limit": 5})
    assert client.runs == []  # the call never happened
    assert any("refused" in line for line in log_lines)


def test_paid_call_under_cap_runs_and_accumulates():
    budget, client, log_lines = make(price=PAID, cap=0.10)
    out = budget.run("litescrape", "/google/trends", {"limit": 5})
    assert out == {"ok": True}
    assert budget.spent == pytest.approx(0.00015)
    assert any("$0.000150" in line for line in log_lines)


def test_receipt_over_cap_stops_further_paid_calls():
    # estimate 0.0001 fits the cap, but the receipt lands at 0.00015: the
    # call happens once, then the run stops paying.
    price = {"type": "PER_CALL", "amount": {"value": 0.0001, "currency": "USD"}}
    budget, client, log_lines = make(price=price, cap=0.0001, receipt_usd=0.00015)
    with pytest.raises(BudgetExceeded):
        budget.run("litescrape", "/google/trends", {"limit": 5})
    assert budget.spent > budget.cap
    # and the next paid call is refused up front
    with pytest.raises(BudgetExceeded):
        budget.run("litescrape", "/google/trends", {"limit": 5})
    assert len(client.runs) == 1


def test_query_params_location_detected_from_inspect():
    budget, client, log_lines = make(price=FREE, where="queryParams")
    budget.run("litescrape", "/google/trends", {"limit": 5})
    sent = client.runs[0]["input"]
    assert "queryParams" in sent and "body" not in sent


def test_async_run_is_polled(monkeypatch):
    budget, client, log_lines = make(price=FREE, status="RUNNING")
    polled = {"status": "COMPLETED", "providerResponse": {"httpStatus": 200},
              "output": {"polled": True}, "cost": {"value": 0}}
    monkeypatch.setattr(budget, "_poll", lambda run_id: polled)
    out = budget.run("everyinfra", "/twitter/trending", {"limit": 5})
    assert out == {"polled": True}


def test_free_429_gets_one_patient_retry(monkeypatch):
    budget, client, log_lines = make(price=FREE)
    calls = {"n": 0}
    original = client.request

    def flaky(path, payload):
        if path == "/v1/run":
            calls["n"] += 1
            if calls["n"] == 1:
                from evidence.monid import MonidError
                raise MonidError("Monid HTTP 429.")
        return original(path, payload)

    monkeypatch.setattr(client, "request", flaky)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    out = budget.run("sft", "/free/x/search", {"query": "x"})
    assert out == {"ok": True}
    assert calls["n"] == 2  # first failed with 429, retry succeeded


def test_paid_429_is_not_retried(monkeypatch):
    budget, client, log_lines = make(price=PAID)
    calls = {"n": 0}
    original = client.request

    def flaky(path, payload):
        if path == "/v1/run":
            calls["n"] += 1
            from evidence.monid import MonidError
            raise MonidError("Monid HTTP 429.")
        return original(path, payload)

    monkeypatch.setattr(client, "request", flaky)
    with pytest.raises(MonidError):
        budget.run("litescrape", "/google/trends", {"limit": 5})
    assert calls["n"] == 1  # no retry for paid providers


def test_upstream_error_raises():
    class BadClient(FakeClient):
        def request(self, path, payload):
            result = super().request(path, payload)
            if path == "/v1/run":
                result["providerResponse"] = {"httpStatus": 500}
            return result
    budget = BudgetMonid(client=BadClient(), cap=0.10)
    budget.MIN_GAP = 0
    with pytest.raises(MonidError):
        budget.run("sft", "/free/x/search", {"query": "x"})


# ------------------------------------------------------------ post parsers

def test_sft_post_parser():
    post = sft_post({"url": "https://x.com/a/status/1", "text": "hi",
                     "author": {"handle": "a"}, "likes": 5, "comments": 2,
                     "reposts": 1, "postedAt": "2026-12-19T00:00:00Z"})
    assert (post.platform, post.text, post.likes, post.comments) == ("x", "hi", 5, 2)
    assert post.engagement == 5 + 4 + 1


def test_scrapecreators_post_parser():
    post = scrapecreators_post({
        "rest_id": "123", "url": "https://x.com/b/status/123",
        "legacy": {"full_text": "food is dignity", "favorite_count": 14251,
                   "reply_count": 145, "retweet_count": 1609,
                   "created_at": "Sun May 08 04:15:28 +0000 2022"},
        "views": 99})
    assert post.text == "food is dignity"
    assert (post.likes, post.comments, post.reposts) == (14251, 145, 1609)


def test_twitterdata_post_parser():
    post = twitterdata_post({"tweet_id": "9", "text": "@a reply", "url": "https://x.com/c/status/9",
                             "author": {"username": "c"},
                             "stats": {"likes": 6, "replies": 1, "reposts": 0, "views": 16652}})
    assert post.is_reply and post.likes == 6 and post.platform == "x"
