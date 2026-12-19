"""Dig one topic across every platform Monid can reach.

Free endpoints first, paid ones inside the run budget (BudgetMonid
refuses anything that would cross the cap). Each platform's search finds
top-level posts; the most-engaged posts' comments are pulled separately,
because that is where people argue. Every call is logged with its cost.
"""
from __future__ import annotations

import json
import time
import urllib.request

from evidence.monid import MonidError

from .monid_budget import BudgetExceeded
from .posts import Post, generic_post, sft_post, scrapecreators_post, tiktok_url, twitterdata_post

POOL_TARGET = 200     # global backstop: stop digging at this many posts

# Per-platform quotas: every platform gets a turn, so one chatty platform
# (X's cached search + reply threads) cannot crowd the rest out.
QUOTAS = {"x": 60, "reddit": 30, "youtube": 20, "tiktok": 30,
          "instagram": 20, "threads": 30, "facebook": 15}


class Dig:
    def __init__(self, budget, log, deadline: float):
        self.budget = budget
        self.log = log
        self.deadline = deadline
        self.posts: list[Post] = []
        self.seen: set[str] = set()
        self.budget_hit = False
        self.counts: dict[str, int] = {}

    def plat_full(self, platform: str) -> bool:
        return self.counts.get(platform, 0) >= QUOTAS.get(platform, 20)

    # -- plumbing ----------------------------------------------------------
    @property
    def full(self) -> bool:
        return self.budget_hit or time.monotonic() >= self.deadline or len(self.posts) >= POOL_TARGET

    def add(self, post: Post) -> None:
        key = post.url or post.text[:100]
        if post.text.strip() and key not in self.seen:
            self.seen.add(key)
            self.posts.append(post)
            self.counts[post.platform] = self.counts.get(post.platform, 0) + 1

    def call(self, provider: str, endpoint: str, inputs: dict, where: str | None = None):
        """One Monid call; MonidError/BudgetExceeded become log lines."""
        if self.budget_hit:
            return None
        try:
            return self.budget.run(provider, endpoint, inputs, where)
        except BudgetExceeded:
            self.budget_hit = True
            self.log("dig.budget", f"{provider} {endpoint}", "cap reached; stopping paid digging")
            return None
        except MonidError as exc:
            self.log("dig", f"{provider} {endpoint}", f"unavailable ({type(exc).__name__}: {str(exc)[:70]})")
            return None

    # -- per-platform digging ----------------------------------------------
    def dig_x(self, phrases: list[str]) -> None:
        for phrase in phrases[:3]:
            if self.full or self.plat_full("x"):
                return
            out = self.call("sft", "/free/x/search", {"query": phrase, "limit": 10})
            items = (out or {}).get("posts") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(sft_post(item))
            self.log("dig.x", phrase[:50], f"{len(items)} posts (free search)")
            if items:
                continue
            # Paid fallback: one page of X search.
            out = self.call("scrapecreators", "/twitter/search-posts", {"query": phrase}, "queryParams")
            items = (out or {}).get("posts") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(scrapecreators_post(item))
            self.log("dig.x-paid", phrase[:50], f"{len(items)} posts (paid page)")
        self.dig_replies()

    def dig_replies(self) -> None:
        tops = sorted((p for p in self.posts if p.platform == "x" and not p.is_reply),
                      key=lambda p: p.engagement, reverse=True)[:4]
        for post in tops:
            if self.full or self.plat_full("x"):
                return
            tweet_id = post.url.split("/status/")[-1].split("?")[0] if "/status/" in post.url else ""
            if not tweet_id:
                continue
            out = self.call("sft", "/free/x/replies", {"post": post.url, "limit": 50})
            replies = (out or {}).get("replies") or []
            if replies:
                for item in replies:
                    if isinstance(item, dict):
                        self.add(sft_post(item, is_reply=True))
                self.log("dig.x-replies", post.url[-30:], f"{len(replies)} replies (free)")
                continue
            out = self.call("twitterdata.io", "/tweets/replies",
                            {"tweet_id": tweet_id, "limit": 100}, "queryParams")
            replies = (out or {}).get("data") or []
            for item in replies:
                if isinstance(item, dict):
                    self.add(twitterdata_post(item))
            self.log("dig.x-replies-paid", post.url[-30:], f"{len(replies)} replies (paid)")

    def dig_reddit(self, phrases: list[str], hashtags: list[str]) -> None:
        seeds: list[str] = []
        # Literal search engines miss long phrases: try terms until hits.
        for phrase in _candidates(phrases, hashtags)[:3]:
            if self.full or self.plat_full("reddit"):
                return
            out = self.call("sft", "/free/reddit/search",
                            {"query": phrase, "sort": "top", "postedWithin": "this-month", "limit": 25})
            items = (out or {}).get("posts") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(generic_post(item, "reddit"))
                    url = item.get("url")
                    if url:
                        seeds.append(str(url))
            self.log("dig.reddit", phrase[:50], f"{len(items)} posts (free)")
            if items:
                break
        for url in seeds[:4]:
            if self.full or self.plat_full("reddit"):
                return
            out = self.call("sft", "/free/reddit/comments", {"post": url, "limit": 25})
            comments = (out or {}).get("comments") or []
            for item in comments:
                if isinstance(item, dict):
                    self.add(generic_post(item, "reddit", is_reply=True))
            self.log("dig.reddit-comments", url[-40:], f"{len(comments)} comments (free)")

    def dig_youtube(self, phrases: list[str], hashtags: list[str]) -> None:
        seeds: list[str] = []
        for phrase in _candidates(hashtags, phrases)[:2]:
            if self.full or self.plat_full("youtube"):
                return
            out = self.call("sft", "/free/youtube/search", {"query": phrase, "limit": 10})
            items = (out or {}).get("videos") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(generic_post(item, "youtube"))
                    url = item.get("url")
                    if url:
                        seeds.append(str(url))
            self.log("dig.youtube", phrase[:50], f"{len(items)} videos (free)")
            if items:
                break
        for url in seeds[:3]:
            if self.full or self.plat_full("youtube"):
                return
            out = self.call("sft", "/free/youtube/comments", {"video": url, "limit": 20})
            comments = (out or {}).get("comments") or []
            for item in comments:
                if isinstance(item, dict):
                    self.add(generic_post(item, "youtube", is_reply=True))
            self.log("dig.youtube-comments", url[-30:], f"{len(comments)} comments (free)")

    def dig_tiktok(self, hashtags: list[str]) -> None:
        seeds: list[str] = []
        for tag in hashtags[:2]:
            if self.full or self.plat_full("tiktok"):
                return
            out = self.call("litescrape", "/tiktok/search-hashtag",
                            {"hashtag": tag.lstrip("#"), "count": 12}, "queryParams")
            items = (out or {}).get("videos") or (out or {}).get("items") or (out or {}).get("data") or []
            for item in items:
                if isinstance(item, dict):
                    url = tiktok_url(item)
                    post = generic_post(item, "tiktok")
                    post.url = post.url or url
                    self.add(post)
                    if url:
                        seeds.append(url)
            self.log("dig.tiktok", tag[:40], f"{len(items)} videos (paid)")
        for url in seeds[:4]:
            if self.full or self.plat_full("tiktok"):
                return
            out = self.call("sft", "/free/tiktok/comments", {"video": url, "limit": 20})
            comments = (out or {}).get("comments") or []
            for item in comments:
                if isinstance(item, dict):
                    self.add(generic_post(item, "tiktok", is_reply=True))
            self.log("dig.tiktok-comments", url[-30:], f"{len(comments)} comments (free)")

    def dig_instagram(self, phrases: list[str], hashtags: list[str]) -> None:
        seeds: list[str] = []
        for phrase in _candidates(phrases, hashtags)[:2]:
            if self.full or self.plat_full("instagram"):
                return
            out = self.call("litescrape", "/instagram/search-popular", {"query": phrase}, "queryParams")
            items = (out or {}).get("posts") or (out or {}).get("items") or (out or {}).get("results") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(generic_post(item, "instagram"))
                    url = item.get("url")
                    if url:
                        seeds.append(str(url))
            self.log("dig.instagram", phrase[:50], f"{len(items)} posts (paid)")
            if items:
                break
        for url in seeds[:2]:
            if self.full or self.plat_full("instagram"):
                return
            out = self.call("sft", "/free/instagram/comments", {"post": url, "limit": 30})
            comments = (out or {}).get("comments") or []
            for item in comments:
                if isinstance(item, dict):
                    self.add(generic_post(item, "instagram", is_reply=True))
            self.log("dig.instagram-comments", url[-30:], f"{len(comments)} comments (free)")

    def dig_threads(self, phrases: list[str], hashtags: list[str]) -> None:
        seeds: list[str] = []
        for phrase in _candidates(hashtags, phrases)[:2]:
            if self.full or self.plat_full("threads"):
                return
            out = self.call("scrapecreators", "/threads/search", {"query": phrase}, "queryParams")
            download = ((out or {}).get("data") or {}).get("download_link")
            if download:
                items = _download_json(download)
                for item in items:
                    if isinstance(item, dict):
                        post = generic_post(item, "threads")
                        self.add(post)
                        url = item.get("url") or item.get("permalink")
                        if url:
                            seeds.append(str(url))
            self.log("dig.threads", phrase[:50], f"{len(seeds)} posts (paid)")
            if seeds:
                break
        for url in seeds[:3]:
            if self.full or self.plat_full("threads"):
                return
            out = self.call("everyinfra", "/threads/comments", {"url": url, "limit": 10})
            comments = (out or {}).get("results") or []
            for item in comments:
                if isinstance(item, dict):
                    self.add(generic_post(item, "threads", is_reply=True))
            self.log("dig.threads-comments", url[-30:], f"{len(comments)} comments (paid)")

    def dig_facebook(self, hashtags: list[str]) -> None:
        for tag in hashtags[:1]:
            if self.full or self.plat_full("facebook"):
                return
            out = self.call("litescrape", "/facebook/hashtag-posts",
                            {"tag": tag.lstrip("#"), "limit": 10}, "queryParams")
            items = (out or {}).get("posts") or (out or {}).get("items") or []
            for item in items:
                if isinstance(item, dict):
                    self.add(generic_post(item, "facebook"))
            self.log("dig.facebook", tag[:40], f"{len(items)} posts (paid)")

    def dig(self, phrases: list[str], hashtags: list[str]) -> list[Post]:
        self.dig_x(phrases)
        self.dig_reddit(phrases, hashtags)
        self.dig_youtube(phrases, hashtags)
        self.dig_tiktok(hashtags or phrases)
        self.dig_instagram(phrases, hashtags)
        self.dig_threads(phrases, hashtags)
        self.dig_facebook(hashtags or phrases)
        return self.posts


def dig_topic(budget, log, phrases: list[str], hashtags: list[str],
              deadline: float) -> list[Post]:
    """One topic, every platform, inside the budget."""
    return Dig(budget, log, deadline).dig(phrases, hashtags)


def _candidates(*groups: list[str]) -> list[str]:
    """Deduped search terms, order preserved."""
    out: list[str] = []
    for group in groups:
        for value in group:
            value = str(value).strip()
            if value and value.lower() not in {o.lower() for o in out}:
                out.append(value)
    return out


def _download_json(url: str, timeout: int = 30) -> list:
    """Fetch a signed provider download link; list-shaped or [] on any error."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Pulse/0.1"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except Exception:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("posts", "threads", "data", "items", "results"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []
