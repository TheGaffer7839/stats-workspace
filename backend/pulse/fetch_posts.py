"""Stage 2 fetching: the posts and replies people write about one topic.

Free X search and replies first, per keyword. Paid search endpoints are
used only when the free calls are rate-limited or unavailable, and only
while the run budget allows - BudgetMonid refuses anything that would
cross the cap.
"""
from __future__ import annotations

import re
import time

from evidence.monid import MonidError

from .monid_budget import BudgetExceeded
from .posts import Post, scrapecreators_post, sft_post, twitterdata_post

TWEET_ID = re.compile(r"/status/(\d+)")

POOL_TARGET = 150   # stop fetching once this many posts are in hand


def _tweet_id(url: str) -> str:
    match = TWEET_ID.search(url or "")
    return match.group(1) if match else ""


def fetch_topic_posts(budget, log, keywords: list[str], deadline: float) -> list[Post]:
    """Posts about the topic: search hits plus replies to the most-engaged."""
    posts: list[Post] = []
    seen: set[str] = set()

    def add(post: Post) -> None:
        key = post.url or post.text[:80]
        if post.text.strip() and key not in seen:
            seen.add(key)
            posts.append(post)

    budget_hit = False

    def search(keyword: str) -> None:
        nonlocal budget_hit
        if budget_hit or time.monotonic() >= deadline:
            return
        try:
            out = budget.run("sft", "/free/x/search", {"query": keyword, "limit": 10})
            items = out.get("posts") or []
            for item in items:
                if isinstance(item, dict):
                    add(sft_post(item))
            log("fetch.search", keyword[:60], f"{len(items)} posts (free)")
            return
        except BudgetExceeded:
            budget_hit = True
            log("fetch.search", keyword[:60], "budget cap reached; no paid fallback")
            return
        except MonidError as exc:
            log("fetch.search", keyword[:60], f"free unavailable ({exc}); trying paid")
        # Paid fallback, inside the cap: one page is enough - volume comes
        # from the reply threads, and paid search calls are the slow part.
        cursor = None
        for _page in range(1):
            if budget_hit or time.monotonic() >= deadline:
                return
            params = {"query": keyword}
            if cursor:
                params["cursor"] = cursor
            try:
                out = budget.run("scrapecreators", "/twitter/search-posts", params)
                items = out.get("posts") or []
                for item in items:
                    if isinstance(item, dict):
                        add(scrapecreators_post(item))
                cursor = out.get("cursor")
                log("fetch.search", keyword[:60], f"{len(items)} posts (paid page)")
                if not cursor:
                    return
            except BudgetExceeded:
                budget_hit = True
                log("fetch.search", keyword[:60], "budget cap reached; stopping search")
                return
            except MonidError as exc:
                log("fetch.search", keyword[:60], f"paid unavailable ({exc})")
                return

    for keyword in keywords[:2]:
        if len(posts) >= POOL_TARGET:
            break
        search(keyword)

    # Replies to the most-engaged top-level posts: where the arguing is.
    tops = sorted((p for p in posts if not p.is_reply),
                  key=lambda p: p.engagement, reverse=True)[:4]
    for post in tops:
        if budget_hit or time.monotonic() >= deadline or len(posts) >= POOL_TARGET:
            break
        tweet_id = _tweet_id(post.url)
        if not tweet_id:
            continue
        try:
            out = budget.run("sft", "/free/x/replies", {"post": post.url, "limit": 50})
            replies = [sft_post(item, is_reply=True)
                       for item in (out.get("replies") or []) if isinstance(item, dict)]
            for reply in replies:
                add(reply)
            log("fetch.replies", post.url[:60], f"{len(replies)} replies (free)")
            continue
        except BudgetExceeded:
            budget_hit = True
            log("fetch.replies", post.url[:60], "budget cap reached; no paid fallback")
            break
        except MonidError as exc:
            log("fetch.replies", post.url[:60], f"free unavailable ({exc}); trying paid")
        try:
            out = budget.run("twitterdata.io", "/tweets/replies",
                             {"tweet_id": tweet_id, "limit": 100})
            replies = [twitterdata_post(item)
                       for item in (out.get("data") or []) if isinstance(item, dict)]
            for reply in replies:
                add(reply)
            log("fetch.replies", post.url[:60], f"{len(replies)} replies (paid)")
        except BudgetExceeded:
            budget_hit = True
            log("fetch.replies", post.url[:60], "budget cap reached; stopping replies")
            break
        except MonidError as exc:
            log("fetch.replies", post.url[:60], f"paid unavailable ({exc})")

    return posts
