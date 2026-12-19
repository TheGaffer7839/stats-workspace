"""Stage 1 tests: trend parsers, failover, topic picking. Offline."""
from __future__ import annotations

import pytest

import pulse.topics as tm
from evidence.monid import MonidError
from pulse import trends
from pulse.monid_budget import BudgetExceeded
from pulse.topics import KeywordSet, TopicPick, TopicPicks


# ---------------------------------------------------------------- parsers

def test_parse_every_source_shape():
    x = trends._parse("x-trends", {"results": [{"name": "Iowa", "rank": 2, "volume": 37319}]})
    assert x == [("Iowa", "rank 2, volume 37319")]

    anyapi = trends._parse("x-trends", {"data": {"items": [
        {"name": "#GSvALN", "rank": 3, "promoted": False}]}})
    assert anyapi == [("#GSvALN", "rank 3")]

    google = trends._parse("google-trends", {"trends": [
        {"query": "mr irrelevant", "traffic": "2000+",
         "articles": [{"title": "NFL draft story"}]}]})
    assert google == [("mr irrelevant", "2000+: NFL draft story")]

    tiktok = trends._parse("tiktok-hashtags", {"results": [
        {"hashtag_name": "silverpalace", "rank": 1, "view_count": 54259408}]})
    assert tiktok == [("#silverpalace", "rank 1, views 54259408")]

    threads = trends._parse("threads-trending", {"results": [
        {"title": "Couple engaged", "summary": "Vogue feature"}]})
    assert threads == [("Couple engaged", "Vogue feature")]


# ------------------------------------------------------------ fetch_trends

class FakeBudget:
    def __init__(self, outputs: dict):
        self.outputs = outputs  # (provider, endpoint) -> output or exception
        self.calls: list[tuple] = []
        self.spent = 0.0

    def run(self, provider, endpoint, inputs, where=None):
        self.calls.append((provider, endpoint))
        value = self.outputs.get((provider, endpoint))
        if isinstance(value, Exception):
            raise value
        return value or {}


def test_fetch_trends_collects_all_labels():
    budget = FakeBudget({
        ("everyinfra", "/twitter/trending"): {"results": [{"name": "Iowa", "rank": 2, "volume": 5}]},
        ("litescrape", "/google/trends"): {"trends": [{"query": "mr irrelevant", "traffic": "2000+"}]},
        ("everyinfra", "/tiktok/trending_hashtags"): {"results": [{"hashtag_name": "silverpalace", "rank": 1, "view_count": 9}]},
        ("everyinfra", "/threads/trending"): {"results": [{"title": "T", "summary": "S"}]},
    })
    log_lines = []
    items = trends.fetch_trends(budget, lambda s, d, o: log_lines.append(f"{s} {d} {o}"))
    labels = {item.source for item in items}
    assert labels == {"x-trends", "google-trends", "tiktok-hashtags", "threads-trending"}
    # anyapi skipped: x-trends already filled by everyinfra
    assert ("anyapi", "/twitter.trends") not in budget.calls


def test_fetch_trends_failover_within_label():
    budget = FakeBudget({
        ("everyinfra", "/twitter/trending"): {"results": []},          # empty
        ("anyapi", "/twitter.trends"): {"data": {"items": [{"name": "Iowa", "rank": 1}]}},
        ("litescrape", "/google/trends"): MonidError("down"),
    })
    items = trends.fetch_trends(budget, lambda s, d, o: None)
    assert [item.name for item in items if item.source == "x-trends"] == ["Iowa"]
    assert ("litescrape", "/google/trends") in budget.calls  # tried, failed, logged, skipped


def test_fetch_trends_budget_stop_is_not_crash():
    budget = FakeBudget({("everyinfra", "/twitter/trending"): BudgetExceeded("cap"),
                         ("litescrape", "/google/trends"): BudgetExceeded("cap")})
    items = trends.fetch_trends(budget, lambda s, d, o: None)
    assert items == []


# ------------------------------------------------------------ topic picks

class OneShot:
    def __init__(self, model, payload):
        self.model = model
        self.payload = payload


def test_pick_topics_requires_items_from_the_trending_data(monkeypatch):
    class Item:
        def __init__(self, name, source="x-trends"):
            self.name = name
            self.source = source
            self.detail = ""

    items = [Item("Iowa"), Item("#GSvALN")]
    seen = {}

    def fake_structured(client, model, instruction, payload):
        seen["payload"] = payload
        assert "trending" in instruction.lower()
        return model(picks=[
            TopicPick(topic="People arguing about a place called Iowa", item="Iowa"),
            TopicPick(topic="Made up discussion", item="Not in the list"),  # dropped
        ])

    monkeypatch.setattr(tm, "structured", fake_structured)
    picks = tm.pick_topics(object(), items)
    assert [p.item for p in picks] == ["Iowa"]  # hallucinated item dropped
    assert seen["payload"]["trends"][0]["item"] == "Iowa"


def test_keywords_deduped_and_capped(monkeypatch):
    def fake_structured(client, model, instruction, payload):
        assert payload == {"topic": "the topic"}
        return model(phrases=["one", "one", "two"],
                     hashtags=["#a", "A", "b", "c"])

    monkeypatch.setattr(tm, "structured", fake_structured)
    result = tm.keywords_for(object(), "the topic")
    assert result["phrases"] == ["one", "two"]      # deduped
    assert result["hashtags"] == ["a", "b", "c"]  # # stripped, case-deduped


def test_pick_instruction_has_no_seeded_subjects():
    for banned in ("football", "politics", "coffee", "nba", "election"):
        assert banned not in tm.PICK_INSTRUCTION.lower()
