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


def _pick(item: dict, *keys) -> object:
    """First present value among candidate keys."""
    for key in keys:
        value = item.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def generic_post(item: dict, platform: str, *, is_reply: bool = False) -> Post:
    """Parse any dict-shaped post from any provider with tolerant keys.

    Shapes differ per platform; this reads the fields each shape uses for
    text, url, author and counts, whichever name it carries. Unknown shapes
    yield a post with whatever text was found - thin input is an answer.
    """
    if not isinstance(item, dict):
        return Post(platform=platform, url="", text=str(item)[:2000], is_reply=is_reply)
    text_value = _pick(item, "text", "full_text", "caption", "title", "body", "content") or ""
    url_value = _pick(item, "url", "permalink", "webviewUrl", "link", "postUrl") or ""
    author_value = _pick(item, "author", "user", "username", "unique_id", "handle")
    likes = _pick(item, "likes", "like_count", "likeCount", "digg_count", "favorite_count", "score")
    comments = _pick(item, "comments", "comment_count", "commentCount", "reply_count", "replies")
    reposts = _pick(item, "reposts", "share_count", "shareCount", "retweet_count", "repost_count")
    views = _pick(item, "views", "play_count", "playCount", "view_count")
    return Post(platform=platform, url=str(url_value), text=str(text_value),
                author=_author(author_value),
                posted_at=str(_pick(item, "postedAt", "created_at", "createTime", "createdAt") or ""),
                likes=_int(likes), comments=_int(comments),
                reposts=_int(reposts), views=_int(views), is_reply=is_reply)


def tiktok_url(item: dict) -> str:
    """Web URL for a raw TikTok item (litescrape shape has no direct url)."""
    for key in ("url", "webviewUrl", "shareUrl"):
        value = item.get(key)
        if isinstance(value, str) and value.startswith("http"):
            return value
    stats = item.get("stats") or {}
    author = item.get("author") or {}
    unique_id = author.get("uniqueId") or author.get("unique_id") or ""
    item_id = item.get("id") or ""
    if unique_id and item_id:
        return f"https://www.tiktok.com/@{unique_id}/video/{item_id}"
    return ""
