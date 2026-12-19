"""Stages 1-2: pick the topics, form the claims, label the posts.

No topic list, keyword list or example subject appears anywhere: the model
reads the trending data and names the discussions where ordinary people
disagree, in everyday language. The model labels; Python counts.
"""
from __future__ import annotations

from typing import Literal

from contract import Model
from llm.client import Chat, ProviderError, structured
from pydantic import Field


class TopicPick(Model):
    topic: str = Field(min_length=6, max_length=160)
    item: str = Field(min_length=1, max_length=200)   # the trend item, verbatim
    source: str = Field(default="", max_length=60)


class TopicPicks(Model):
    picks: list[TopicPick] = Field(default_factory=list, max_length=8)


class KeywordSet(Model):
    phrases: list[str] = Field(default_factory=list, max_length=3)
    hashtags: list[str] = Field(default_factory=list, max_length=4)


class ClaimForm(Model):
    claim: str = Field(min_length=8, max_length=240)
    question: str = Field(min_length=8, max_length=300)


class Label(Model):
    i: int = Field(ge=0, le=9999)   # index of the post this label is for
    label: Literal["agree", "disagree", "unrelated"]
    why: str = Field(default="", max_length=120)


class LabelBatch(Model):
    labels: list[Label] = Field(default_factory=list, max_length=40)


PICK_INSTRUCTION = (
    "You are given trending items from social platforms right now, taken from "
    "the platforms' own trending lists. Choose the items that ordinary people "
    "have real opinions about: discussions of everyday life where normal people "
    "would agree or disagree - whether a habit or practice is right or wrong, "
    "what is good value, how things should be done, and the like. Reject bare "
    "names with no position, product launches, breaking-news headlines with "
    "nothing to argue about, and results or scores nobody disputes. Reject "
    "discussions centred on one specific new product, celebrity or news event "
    "even when people argue about it - the argument must be about a general "
    "pattern, not the event itself. Prefer discussions whose factual core "
    "published statistics actually measure: what things cost, how often, how "
    "much, how safe, how healthy, what works better - the kind of thing "
    "statistics offices and public data actually measure: prices and costs, "
    "savings and inflation, health outcomes, safety rates, weather, "
    "participation and standings. For each choice, "
    "describe the discussion in plain everyday words - that description is the "
    "topic - and name the trend item verbatim and its source. Up to 8, best "
    "first. If nothing in the list is worth arguing about, return an empty "
    "list. Never invent an item that is not in the list."
)

KEYWORD_INSTRUCTION = (
    "Write search terms that would find posts by ordinary people discussing "
    "this topic on social platforms. Phrases: 2 to 3 short searches in the "
    "plain words people actually type (synonyms, the names involved, how an "
    "everyday person would phrase it). Hashtags: 2 to 4 tags people put on "
    "such posts, with or without the #. Use only the topic's own subject; "
    "add no outside subject."
)

CLAIM_INSTRUCTION = (
    "Write the claim as one side's factual assertion in this discussion - "
    "the statement the other side disputes. It may be a direction or a "
    "degree - rising, falling, more, less, the biggest cause, better, "
    "worse - as long as it is about one thing published data could "
    "measure: how much, how many, how often, how long, or which cause "
    "weighs most. One assertion only: no semicolons, no 'and also', no "
    "second claim. Do not invent precise thresholds nobody in the "
    "discussion argues about (no 'by 30%', no exact injury counts). Keep "
    "it general - not a description of one specific news event or product "
    "- and stay on the discussion's own subject. The question asks for the "
    "underlying metric the claim is about - its rate, its trend, its "
    "ranking - phrased as one lookup a statistics service could make: "
    "'What is the rate of...?', 'What is the trend in...?', 'What is the "
    "main cause of...?'. Never phrase the question as the comparison "
    "itself: the words 'compared', 'comparison', 'than', 'between' never "
    "appear in it, and it never joins two alternatives. No platform names, "
    "no usernames, no quoted posts."
)

LABEL_INSTRUCTION = (
    "For each post, decide its position on the claim: 'agree' if the post "
    "takes the claim's side, 'disagree' if it takes the opposite side, "
    "'unrelated' if it does not take a position on the claim at all. Judge "
    "the post's own stance; never guess from the author or from platform. "
    "Return exactly one entry per post, each with that post's index i and "
    "its label."
)


def pick_topics(client: Chat, trend_items: list) -> list[TopicPick]:
    """Pick the arguable everyday topics from the trending items. Only items
    that actually appear in the trending data survive, and each pick's source
    is grounded in the data - a hallucinated pick is dropped, never repaired."""
    payload = {"trends": [{"source": t.source, "item": t.name, "detail": t.detail}
                          for t in trend_items]}
    result = structured(client, TopicPicks, PICK_INSTRUCTION, payload)
    known = {t.name.strip().lower(): t for t in trend_items}
    picks = []
    for pick in result.picks:
        match = known.get(pick.item.strip().lower())
        if match is not None:
            pick.source = match.source
            picks.append(pick)
    return picks


def keywords_for(client: Chat, topic: str) -> dict:
    """Search terms built from the topic's own words, for stage 2:
    {"phrases": [...], "hashtags": [...]}, deduped and capped."""
    result = structured(client, KeywordSet, KEYWORD_INSTRUCTION, {"topic": topic})

    def clean(values: list[str], cap: int) -> list[str]:
        out: list[str] = []
        for value in values:
            value = str(value).strip().lstrip("#")
            if value and value.lower() not in {o.lower() for o in out}:
                out.append(value)
        return out[:cap]

    return {"phrases": clean(result.phrases, 3),
            "hashtags": clean(result.hashtags, 4)}


def make_claim(client: Chat, pick: TopicPick, posts: list) -> ClaimForm:
    """One plain claim from the discussion around this trending item."""
    return structured(client, ClaimForm, CLAIM_INSTRUCTION,
                      {"topic": pick.topic, "trend_item": pick.item,
                       "posts": [{"text": str(getattr(p, "text", ""))[:350]}
                                 for p in posts[:20]]})


def label_posts(client: Chat, claim: str, posts: list, batch_size: int = 40,
                log=None, topic: str = "") -> list[str]:
    """Label each post against the claim. Python aligns; the model only labels.
    A batch the model gets wrong is marked unrelated and logged - never
    silently repaired."""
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
        # Explicit alignment by index: a post the model did not label is
        # marked unrelated and logged - never silently repaired.
        by_index = {}
        for item in result.labels:
            if 0 <= item.i < len(batch):
                by_index[item.i] = str(item.label)
        missing = 0
        for offset in range(len(batch)):
            label = by_index.get(offset)
            if label in ("agree", "disagree", "unrelated"):
                labels.append(label)
            else:
                missing += 1
                labels.append("unrelated")
        if missing and log:
            log("labels", f"batch {start}",
                f"{missing} of {len(batch)} posts unlabeled; marked unrelated")
    return labels
