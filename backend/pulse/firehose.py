"""Stages 1-2: what people are posting about now, without seeding topics.

The firehose is structural, never topical:
- Reddit's own popular feed when that endpoint is up (the platform's own
  definition of what is popular right now);
- platform-scoped searches for X posts ("site:x.com"), which ask for posts
  about nothing in particular;
- social links that appear inside the fetched posts themselves (Reddit,
  TikTok, YouTube, Instagram URLs people actually shared): their comment
  threads are fetched too. Links come from the posts, never from a list
  the pipeline holds.

Topics are discovered later, from the posts themselves.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from evidence.monid import MonidError

from .monid_social import PaidBlocked, SocialMonid

LINK_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("reddit", re.compile(r"https?://(?:www\.)?reddit\.com/r/[\w.-]+/comments/[\w]+", re.I)),
    ("tiktok", re.compile(r"https?://(?:www\.)?tiktok\.com/@[\w.-]+/video/\d+", re.I)),
    ("youtube", re.compile(r"(?:https?://youtu\.be/[\w-]{11}|https?://(?:www\.)?youtube\.com/(?:watch\?v=[\w-]{11}|shorts/[\w-]{11}))", re.I)),
    ("instagram", re.compile(r"https?://(?:www\.)?instagram\.com/(?:p|reel)/[\w-]+", re.I)),
]

COMMENTS_ENDPOINT = {
    "reddit": "/free/reddit/comments",
    "tiktok": "/free/tiktok/comments",
    "youtube": "/free/youtube/comments",
    "instagram": "/free/instagram/comments",
}


@dataclass
class Post:
    """One fetched unit: a post, a reply or a comment. Input only - the
    text never leaves this process; only counts and labels reach the file."""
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


@dataclass
class Thread:
    post: Post
    replies: list = field(default_factory=list)


@dataclass
class Firehose:
    posts: list = field(default_factory=list)                # every post fetched
    threads: list = field(default_factory=list)              # threads with replies
    notes: list = field(default_factory=list)                # what was tried


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _author(value) -> str:
    if isinstance(value, dict):
        return str(value.get("handle") or value.get("displayName") or "")
    return str(value or "")


def x_post(item: dict, *, is_reply: bool = False) -> Post:
    return Post(platform="x", url=str(item.get("url") or ""),
                text=str(item.get("text") or ""), author=_author(item.get("author")),
                posted_at=str(item.get("postedAt") or ""), likes=_int(item.get("likes")),
                comments=_int(item.get("comments")), reposts=_int(item.get("reposts")),
                views=_int(item.get("views")), is_reply=is_reply)


def _comment_posts(items, platform: str, url: str) -> list:
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        out.append(Post(platform=platform, url=url, text=text,
                        author=_author(item.get("author")),
                        posted_at=str(item.get("postedAt") or ""),
                        likes=_int(item.get("likes")), comments=_int(item.get("replies")),
                        is_reply=True))
    return out


def social_links(texts) -> list:
    """Social links that appear inside fetched posts, deduped, in order."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for text in texts:
        for platform, pattern in LINK_PATTERNS:
            for match in pattern.findall(str(text or "")):
                url = match if isinstance(match, str) else match[0]
                if url not in seen:
                    seen.add(url)
                    out.append((platform, url))
    return out


def structural_queries(today) -> list[str]:
    """Firehose queries scoped by platform, popularity and recency only.

    These carry no subject words: they ask X for what is viral and recent,
    which is exactly "what people are posting about now" with no topic
    seeded by this pipeline. Operators are X/Google search syntax, verified
    live: results differ per operator and engagement filters are honoured.
    """
    from datetime import timedelta
    return [
        "site:x.com",
        f"site:x.com after:{(today - timedelta(days=14)).isoformat()} min_faves:500",
        f"site:x.com after:{(today - timedelta(days=3)).isoformat()} min_faves:100",
    ]


def _reddit_popular(social: SocialMonid, log, deadline: float) -> list:
    out = social.run("/free/reddit/subreddit-posts",
                     {"subreddit": "popular", "sort": "hot", "limit": 25}, deadline)
    items = out.get("posts") or out.get("items") or out.get("data") or []
    posts = []
    for item in items:
        if not isinstance(item, dict):
            continue
        data = item.get("data") if isinstance(item.get("data"), dict) else item
        title = str(data.get("title") or "").strip()
        url = str(data.get("url") or data.get("permalink") or "")
        if not title and not url:
            continue
        posts.append(Post(platform="reddit", url=url, text=title,
                          author=_author(data.get("author")),
                          posted_at=str(data.get("created_utc") or ""),
                          likes=_int(data.get("score")),
                          comments=_int(data.get("num_comments"))))
    log("firehose.reddit", "popular feed", f"{len(posts)} posts")
    return posts


def firehose(social: SocialMonid, log, deadline: float) -> Firehose:
    """Collect what is being posted now: popular feed, X posts, shared links."""
    import time
    notes: list[str] = []
    posts: list[Post] = []

    # 1) Platform-scoped X searches: viral, recent, and baseline - no topics.
    from datetime import date
    seen_urls: set[str] = set()
    search_fails = 0
    for query in structural_queries(date.today()):
        if time.monotonic() >= deadline or search_fails >= 2:
            break
        try:
            out = social.run("/free/x/search", {"query": query, "limit": 10}, deadline)
            items = out.get("posts") or []
            added = 0
            for item in items:
                if not isinstance(item, dict):
                    continue
                post = x_post(item)
                key = post.url or post.text[:80]
                if key in seen_urls:
                    continue
                seen_urls.add(key)
                posts.append(post)
                added += 1
            log("firehose.x", query[:70], f"{len(items)} posts, {added} new")
            search_fails = 0
            notes.append("structural X searches consulted")
        except (MonidError, PaidBlocked) as exc:
            search_fails += 1
            log("firehose.x", query[:70], f"unavailable ({exc})")

    # 3) Threads: replies to the most-engaged X posts, and comment threads
    # on the social links that appeared inside the fetched posts.
    threads: list[Thread] = []
    x_posts = sorted((p for p in posts if p.platform == "x"),
                     key=lambda p: p.engagement, reverse=True)
    reply_fails = 0
    for post in x_posts[:8]:
        if time.monotonic() >= deadline or reply_fails >= 2:
            break
        try:
            out = social.run("/free/x/replies", {"post": post.url, "limit": 50}, deadline)
            replies = [x_post(item, is_reply=True)
                       for item in (out.get("replies") or []) if isinstance(item, dict)]
            threads.append(Thread(post=post, replies=replies))
            log("threads.x", post.url[:60], f"{len(replies)} replies")
            reply_fails = 0
        except (MonidError, PaidBlocked) as exc:
            reply_fails += 1
            log("threads.x", post.url[:60], f"unavailable ({exc})")

    # Links may live in the post text or in the post's own url (a Reddit
    # permalink IS a comment thread address). Both come from fetched posts.
    links = social_links([p.text for p in posts] + [p.url for p in posts])
    for platform, url in links[:8]:
        if time.monotonic() >= deadline:
            break
        endpoint = COMMENTS_ENDPOINT.get(platform)
        if not endpoint:
            continue
        try:
            key = "video" if platform in ("tiktok", "youtube") else "post"
            out = social.run(endpoint, {key: url, "limit": 20}, deadline)
            replies = _comment_posts(out.get("comments") or [], platform, url)
            threads.append(Thread(post=Post(platform=platform, url=url, text=""),
                                  replies=replies))
            log("threads.links", f"{platform} {url[:56]}", f"{len(replies)} comments")
        except (MonidError, PaidBlocked) as exc:
            log("threads.links", f"{platform} {url[:56]}", f"unavailable ({exc})")

    # 4) Reddit's own popular feed last: the platform's firehose when it is
    # up, but never at the cost of the X budget under rate limiting.
    if time.monotonic() < deadline:
        try:
            posts.extend(_reddit_popular(social, log, deadline))
            notes.append("reddit popular feed consulted")
        except (MonidError, PaidBlocked) as exc:
            notes.append(f"reddit popular feed unavailable ({exc}); continuing without it")

    return Firehose(posts=posts, threads=threads, notes=notes)
