"""One fetched post, whatever platform or provider it came from.

Posts are input only: their text never reaches var/pulse.json - only
counts, labels and shares do.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Post:
    platform: str
    url: str
    text: str
    author: str = ""
    posted_at: str = ""
    likes: int = 0
    comments: int = 0
    reposts: int = 0
    views: int = 0
    is_reply: bool = False

    @property
    def engagement(self) -> int:
        return self.likes + self.comments * 2 + self.reposts


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _author(value) -> str:
    if isinstance(value, dict):
        return str(value.get("handle") or value.get("username")
                   or value.get("displayName") or value.get("name") or "")
    return str(value or "")


def sft_post(item: dict, *, is_reply: bool = False) -> Post:
    """sft /free/x/search and /free/x/replies shape."""
    return Post(platform="x", url=str(item.get("url") or ""),
                text=str(item.get("text") or ""),
                author=_author(item.get("author")),
                posted_at=str(item.get("postedAt") or ""),
                likes=_int(item.get("likes")), comments=_int(item.get("comments")),
                reposts=_int(item.get("reposts")), views=_int(item.get("views")),
                is_reply=is_reply)


def scrapecreators_post(item: dict) -> Post:
    """scrapecreators /twitter/search-posts shape: raw X tweet objects."""
    legacy = item.get("legacy") or {}
    return Post(platform="x", url=str(item.get("url") or ""),
                text=str(legacy.get("full_text") or ""),
                author=_author(item.get("core", {}).get("user_results", {})
                               .get("result", {}).get("core", {}).get("legacy", {})),
                posted_at=str(legacy.get("created_at") or ""),
                likes=_int(legacy.get("favorite_count")),
                comments=_int(legacy.get("reply_count")),
                reposts=_int(legacy.get("retweet_count")),
                views=_int(item.get("views")))


def twitterdata_post(item: dict) -> Post:
    """twitterdata.io /tweets/replies shape."""
    stats = item.get("stats") or {}
    return Post(platform="x", url=str(item.get("url") or ""),
                text=str(item.get("text") or ""),
                author=_author(item.get("author")),
                posted_at=str(item.get("created_at") or ""),
                likes=_int(stats.get("likes")), comments=_int(stats.get("replies")),
                reposts=_int(stats.get("reposts")), views=_int(stats.get("views")),
                is_reply=True)
