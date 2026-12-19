"""Stages 3-4: let the topics come from the posts.

No topic list, keyword list or example subject appears anywhere in these
prompts: the model reads what people actually posted and names the
discussions where they clearly disagree, in everyday language. The shares
are never computed here - the model labels, Python counts.
"""
from __future__ import annotations

from typing import Literal

from contract import Model
from llm.client import Chat, ProviderError, structured
from pydantic import Field


class TopicFound(Model):
    topic: str = Field(min_length=3, max_length=120)
    evidence: list[int] = Field(default_factory=list, max_length=16)
    disagreement: str = Field(default="", max_length=300)


class TopicSet(Model):
    topics: list[TopicFound] = Field(default_factory=list, max_length=4)


class ClaimForm(Model):
    claim: str = Field(min_length=8, max_length=240)
    question: str = Field(min_length=8, max_length=300)


class QuerySet(Model):
    queries: list[str] = Field(default_factory=list, max_length=4)


class Label(Model):
    label: Literal["agree", "disagree", "unrelated"]
    why: str = Field(default="", max_length=120)


class LabelBatch(Model):
    labels: list[Label] = Field(default_factory=list, max_length=40)


DISCOVERY_INSTRUCTION = (
    "You are reading posts, replies and comments that people published on "
    "social platforms, in the order they were fetched. Name the discussions "
    "in this text where people clearly disagree: real opposing positions "
    "with real engagement between them, not merely different topics. "
    "Describe each discussion in plain everyday words, without naming any "
    "poster. Cite the index numbers of the posts or comments that show the "
    "disagreement. Never invent a discussion that is not in the text; if "
    "the text holds no clear disagreement, return an empty list."
)

CLAIM_INSTRUCTION = (
    "Turn the discussion into one checkable claim: a single plain statement "
    "people could agree or disagree with, and the same claim phrased as a "
    "question a statistics service could check against real published data. "
    "Use only what the discussion is actually about. No platform names, no "
    "usernames, no quoted posts."
)

EXPANSION_INSTRUCTION = (
    "Write 2 to 4 short search queries that would find more posts taking a "
    "position on this claim. Every query must start with 'site:x.com' so it "
    "stays scoped to the X platform. Use only words from the claim and the "
    "discussion; add no outside topic."
)

LABEL_INSTRUCTION = (
    "For each post, decide its position on the claim: 'agree' if the post "
    "takes the claim's side, 'disagree' if it takes the opposite side, "
    "'unrelated' if it does not take a position on the claim at all. Judge "
    "the post's own stance; never guess from the author or from platform."
)


def _units(units) -> list[dict]:
    return [{"i": i, "platform": getattr(u, "platform", ""),
             "text": str(getattr(u, "text", ""))[:350]}
            for i, u in enumerate(units)]


def discover_topics(client: Chat, units: list) -> list[TopicFound]:
    """Name the discussions in these posts where people clearly disagree."""
    result = structured(client, TopicSet, DISCOVERY_INSTRUCTION,
                        {"posts": _units(units)})
    return [t for t in result.topics if t.topic.strip()]


def make_claim(client: Chat, topic: TopicFound, units: list) -> ClaimForm:
    evidence = [units[i] for i in topic.evidence if 0 <= i < len(units)]
    return structured(client, ClaimForm, CLAIM_INSTRUCTION,
                      {"topic": topic.topic,
                       "disagreement": topic.disagreement,
                       "posts": _units(evidence or units[:12])})


def expansion_queries(client: Chat, claim: str) -> list[str]:
    result = structured(client, QuerySet, EXPANSION_INSTRUCTION, {"claim": claim})
    out = []
    for query in result.queries:
        query = str(query).strip()
        if query and not query.lower().startswith("site:x.com"):
            query = "site:x.com " + query
        if query and query not in out:
            out.append(query)
    return out[:4]


def label_posts(client: Chat, claim: str, posts: list, batch_size: int = 30,
                log=None, topic: str = "") -> list[str]:
    """Label each post against the claim. Python aligns; the model only labels."""
    labels: list[str] = []
    for start in range(0, len(posts), batch_size):
        batch = posts[start:start + batch_size]
        payload = {"claim": claim,
                   "posts": [{"i": i, "text": str(p.text)[:500]} for i, p in enumerate(batch)]}
        if topic:
            payload["topic"] = topic
        try:
            result = structured(client, LabelBatch, LABEL_INSTRUCTION, payload)
        except (ProviderError, ValueError) as exc:
            if log:
                log("labels", f"batch {start}", f"failed ({exc}); batch dropped")
            labels.extend("unrelated" for _ in batch)
            continue
        got = result.labels
        if len(got) != len(batch):
            if log:
                log("labels", f"batch {start}",
                    f"{len(got)} labels for {len(batch)} posts; batch dropped")
            labels.extend("unrelated" for _ in batch)
            continue
        labels.extend(str(item.label) for item in got)
    return labels
