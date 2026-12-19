"""Stage 1: what people are discussing right now, from trending lists.

The trend items come from the platforms' own trending endpoints - X trends,
Google trending searches, TikTok trending hashtags, Threads trending. This
pipeline holds no topic list, keyword list or example subject: it reads the
trending data and lets the model pick what ordinary people argue about.
"""
from __future__ import annotations

from dataclasses import dataclass

from evidence.monid import MonidError

from .monid_budget import BudgetExceeded, BudgetMonid


@dataclass
class TrendItem:
    source: str    # x-trends | google-trends | tiktok-hashtags | threads-trending
    name: str      # the trend item as the platform gives it
    detail: str    # rank / traffic / summary context
    provider: str
    endpoint: str


# Source order matters: per label, the next source is only tried when the
# previous one produced nothing (failover, not duplication).
SOURCES: list[tuple[str, str, str, dict]] = [
    ("x-trends", "everyinfra", "/twitter/trending", {"limit": 50}),
    ("x-trends", "anyapi", "/twitter.trends", {"limit": 50, "max_cost_usd": 0.005}),
    ("google-trends", "litescrape", "/google/trends", {"limit": 50}),
    ("tiktok-hashtags", "everyinfra", "/tiktok/trending_hashtags", {"time_window": "7d"}),
    ("threads-trending", "everyinfra", "/threads/trending", {}),
]


def _parse(source: str, out: dict) -> list[tuple[str, str]]:
    """(name, detail) pairs out of each provider's output shape."""
    items: list[tuple[str, str]] = []
    if source == "x-trends" and "results" in out:
        for item in out.get("results") or []:
            if isinstance(item, dict) and item.get("name"):
                items.append((str(item["name"]),
                              f"rank {item.get('rank')}, volume {item.get('volume')}"))
    elif source == "x-trends":  # anyapi shape: data.items
        for item in ((out.get("data") or {}).get("items") or []):
            if isinstance(item, dict) and item.get("name"):
                items.append((str(item["name"]), f"rank {item.get('rank')}"))
    elif source == "google-trends":
        for item in out.get("trends") or []:
            if isinstance(item, dict) and item.get("query"):
                first = (item.get("articles") or [{}])
                title = first[0].get("title") if isinstance(first[0], dict) else ""
                detail = str(item.get("traffic") or "")
                if title:
                    detail = f"{detail}: {title}" if detail else str(title)
                items.append((str(item["query"]), detail[:200]))
    elif source == "tiktok-hashtags":
        for item in out.get("results") or []:
            if isinstance(item, dict) and item.get("hashtag_name"):
                items.append((f"#{item['hashtag_name']}",
                              f"rank {item.get('rank')}, views {item.get('view_count')}"))
    elif source == "threads-trending":
        for item in out.get("results") or []:
            if isinstance(item, dict) and item.get("title"):
                items.append((str(item["title"]), str(item.get("summary") or "")[:200]))
    return items


def fetch_trends(budget: BudgetMonid, log) -> list[TrendItem]:
    """Every trending source, one shot each; failures are logged and skipped.
    Missing data is an answer, not an error."""
    items: list[TrendItem] = []
    filled_labels: set[str] = set()
    for source, provider, endpoint, body in SOURCES:
        if source in filled_labels:
            continue  # this label already has data; no duplicate spend
        try:
            out = budget.run(provider, endpoint, body)
            parsed = _parse(source, out)
            for name, detail in parsed:
                items.append(TrendItem(source=source, name=name, detail=detail,
                                       provider=provider, endpoint=endpoint))
            if parsed:
                filled_labels.add(source)
            log("trends", f"{provider} {endpoint}", f"{len(parsed)} items")
        except (MonidError, BudgetExceeded) as exc:
            log("trends", f"{provider} {endpoint}",
                f"unavailable ({type(exc).__name__}: {str(exc)[:80]})")
    return items
