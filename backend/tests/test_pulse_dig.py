"""Dig tests: multi-platform fetcher with fakes. Offline, no money."""
from __future__ import annotations

import pytest

from evidence.monid import MonidError
from pulse import dig as dig_mod
from pulse.dig import Dig
from pulse.monid_budget import BudgetExceeded


class FakeBudget:
    """Returns stubbed outputs per (provider, endpoint); unknown -> MonidError."""

    def __init__(self, outputs):
        self.outputs = outputs
        self.calls: list[tuple] = []
        self.spent = 0.0

    def run(self, provider, endpoint, inputs, where=None):
        self.calls.append((provider, endpoint))
        value = self.outputs.get((provider, endpoint))
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise MonidError("not stubbed")
        return value


def make_dig(outputs, deadline=1e12):
    log_lines = []
    budget = FakeBudget(outputs)
    dig = Dig(budget, lambda s, d, o: log_lines.append(f"{s} {d} {o}"), deadline)
    return dig, budget, log_lines


# ------------------------------------------------------------- reddit parsing

def test_reddit_search_and_comments():
    dig, budget, _ = make_dig({
        ("sft", "/free/reddit/search"): {"posts": [
            {"url": "https://reddit.com/r/x/comments/1/t", "title": "Is the vaccine safe?",
             "likes": 100, "comments": 40, "author": {"handle": "a"}}]},
        ("sft", "/free/reddit/comments"): {"comments": [
            {"text": "yes it is", "likes": 5}, {"text": "no it is not", "likes": 3}]},
    })
    dig.dig_reddit(["vaccine safety"], [])
    posts = dig.posts
    assert [p.platform for p in posts] == ["reddit", "reddit", "reddit"]
    assert posts[0].is_reply is False and posts[1].is_reply is True
    assert posts[0].likes == 100 and posts[1].likes == 5
    assert ("sft", "/free/reddit/comments") in budget.calls


# ------------------------------------------------------------ threads shape

def test_threads_download_link_and_comments(monkeypatch):
    monkeypatch.setattr(dig_mod, "_download_json", lambda url, timeout=30: [
        {"text": "AI in the tower?", "url": "https://threads.net/@a/post/1",
         "like_count": 12, "reply_count": 4}])
    dig, budget, _ = make_dig({
        ("scrapecreators", "/threads/search"): {"data": {"download_link": "https://signed"}},
        ("everyinfra", "/threads/comments"): {"results": [{"text": "safer than humans", "likes": 2}]},
    })
    dig.dig_threads(["ai air traffic"], [])
    posts = dig.posts
    assert posts[0].platform == "threads" and posts[0].likes == 12
    assert posts[1].is_reply is True
    assert ("everyinfra", "/threads/comments") in budget.calls


def test_download_json_shapes(monkeypatch):
    import io
    import json as _json

    class FakeResp:
        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return _json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout=30):
        return FakeResp({"posts": [{"text": "x"}]})

    monkeypatch.setattr(dig_mod.urllib.request, "urlopen", fake_urlopen)
    assert dig_mod._download_json("https://signed") == [{"text": "x"}]

    def bad_urlopen(request, timeout=30):
        raise OSError("network down")

    monkeypatch.setattr(dig_mod.urllib.request, "urlopen", bad_urlopen)
    assert dig_mod._download_json("https://signed") == []


# ------------------------------------------------------------- budget stop

def test_budget_exceeded_stops_paid_digging():
    dig, budget, log_lines = make_dig({
        ("scrapecreators", "/twitter/search-posts"): BudgetExceeded("cap"),
        ("litescrape", "/tiktok/search-hashtag"): {"videos": []},
    })
    # free X search fails too -> paid fallback -> BudgetExceeded -> everything stops
    dig.dig_x(["some phrase"])
    assert dig.budget_hit is True
    # later platforms make no calls at all
    calls_before = len(budget.calls)
    dig.dig_tiktok(["#tag"])
    assert len(budget.calls) == calls_before
    assert any("cap reached" in line for line in log_lines)


# ------------------------------------------------------------ tiktok url

def test_tiktok_url_from_author_and_id():
    from pulse.posts import tiktok_url
    url = tiktok_url({"id": "7300000001", "author": {"uniqueId": "healthfacts"}})
    assert url == "https://www.tiktok.com/@healthfacts/video/7300000001"
    assert tiktok_url({"url": "https://www.tiktok.com/@a/video/1"}) == \
        "https://www.tiktok.com/@a/video/1"
    assert tiktok_url({}) == ""


# ------------------------------------------------------------ dedup

def test_duplicate_posts_are_counted_once():
    dig, _, _ = make_dig({
        ("sft", "/free/reddit/search"): {"posts": [
            {"url": "https://reddit.com/r/x/comments/1/t", "title": "same post"}]},
    })
    dig.dig_reddit(["a"], [])
    dig.dig_reddit(["a"], [])  # same seed again
    assert len(dig.posts) == 1
