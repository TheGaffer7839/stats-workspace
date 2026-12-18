"""Step 1: understand the question before anything is sourced.

One fast LLM call returns a strict, validated reading: a plain restatement,
the entities (each real / unknown / nonexistent), the measure, the time scope
(with the default chosen when none was asked), the comparison type, the area
of life, any trick or ambiguity, and the depth ("quick fact" or "analysis").
The model sees the playbook summaries so it knows what each area's tables
look like.

Rules never decide meaning here. They only validate the model's output
(shapes, dates, known areas) and add flags the model may have missed:
known-nonexistent things, questions about the future, and names the reading
spelled differently from the question (a typo must be said out loud, never
silently repaired).
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import Field

from contract import Model
from discovery.planner import sanity_flags
from discovery.playbook import SHAPES, load_all
from llm.client import ProviderError, structured
from sources import _today

Depth = Literal["quick fact", "analysis"]
Shape = Literal["over time", "entities with attributes", "events", "counts by category", "rankings"]
Comparison = Literal["lookup", "rank", "versus", "over time", "relationship", "share", "list"]
EntityKind = Literal["person", "team", "country", "region", "city", "currency", "company", "product",
                     "work", "event", "organization", "food", "species", "celestial body", "other"]
IssueKind = Literal["typo", "nonexistent", "impossible", "forecast", "ambiguous", "premise"]

assert set(Shape.__args__) == set(SHAPES)


class Entity(Model):
    name: str = Field(min_length=1, max_length=120)
    kind: EntityKind
    status: Literal["real", "unknown", "nonexistent"]
    note: str = Field("", max_length=240)


class Issue(Model):
    kind: IssueKind
    message: str = Field(min_length=3, max_length=320)
    options: list[str] = Field(default_factory=list, max_length=4)
    source: Literal["model", "rule"] = "model"


class TimeScope(Model):
    asked: str = Field("", max_length=80, description="the time the question names, verbatim meaning; empty if none")
    chosen: str = Field(min_length=1, max_length=80, description="the window used; equals asked, or a sensible default")
    default_used: bool
    start: date | None = None
    end: date | None = None


class Need(Model):
    row: str = Field(min_length=1, max_length=80, description="one row per what")
    columns: list[str] = Field(min_length=2, max_length=10)


class Interpretation(Model):
    restatement: str = Field(min_length=5, max_length=300)
    category: str = Field(min_length=1, max_length=40)
    depth: Depth
    entities: list[Entity] = Field(default_factory=list, max_length=6)
    measure: str = Field("", max_length=80)
    unit: str | None = Field(None, max_length=40)
    time: TimeScope
    comparison: Comparison
    direction: Literal["highest", "lowest"] | None = None
    shape: Shape
    issues: list[Issue] = Field(default_factory=list, max_length=6)
    need: Need
    topic: str = Field("", max_length=120, description="likely title of a reference article or dataset holding the answer")


INSTRUCTION = (
    "You read questions for a statistics app before any data is looked up. Understand what the person "
    "means, like a careful analyst, then describe it. restatement: one plain sentence of what will be "
    "answered, naming the measure, the entities and the time window. category: the one area id from "
    "'areas' for the area of life the question is about, even when that area's usual table looks "
    "different ('_generic' only if no area fits). entities: the real-world things "
    "named or clearly implied, each with kind and status: 'real' if you know it exists, 'nonexistent' if "
    "it cannot exist (an invented country, a currency that does not exist, a work that was never made), "
    "'unknown' if you cannot tell. measure: what is counted or measured, in plain words; unit if obvious. "
    "time: asked = the window the question names ('' if none); chosen = the window to use; when none is "
    "named choose a sensible default for the area and set default_used true; start/end as ISO dates when "
    "they can be pinned, using 'today'. 'this season' / 'last season' mean the season in progress on "
    "'today' / the one before it; seasons spanning two years are named by both years. comparison: lookup (one value), rank (who is top), versus (two or "
    "more named things), over time (a trend), relationship (does X go with Y), share (how often / what "
    "percent), list. direction: 'highest' or 'lowest' when the question ranks or asks for a maximum or "
    "minimum, else null. shape: the table shape that answers it. depth: 'quick fact' when one value, name or "
    "short list answers it directly; 'analysis' when answering means comparing many observations: whether "
    "a difference, trend, relationship or stability holds across groups, places or time (even if the "
    "result could be summed up in one sentence). issues: say out loud anything you must "
    "not silently repair: typo (misspelled name; message says what you read it as), nonexistent, "
    "impossible (the thing cannot exist or cannot be measured even in principle; data that is merely hard "
    "to find is NOT impossible, finding it is a later step), forecast (asks about the future; data cannot exist yet), "
    "ambiguous (only when two real readings would give materially different answers; give options; "
    "a missing time window is not ambiguous, choose a default instead), premise (the question assumes "
    "something false). Nicknames and short forms are not typos. Usually there are no issues. Give up to 3 real "
    "options people most likely meant. need: the smallest table that answers it: row = one row per what, "
    "columns = the columns it needs (measure included). topic: the likely title of an encyclopedia article "
    "or dataset that holds the answer (a plain search phrase). If 'previous' is given, the question is a "
    "follow-up: read it in that context and restate the full combined question. Never invent numbers."
)


def summaries(playbooks: dict | None = None) -> list[dict]:
    """Compact area descriptions the model reads as context."""
    out = []
    for area, doc in sorted((playbooks or load_all()).items()):
        out.append({
            "area": area,
            "label": doc["label"],
            "about": f"{doc['primary_entity'] or 'anything'}; measures: "
                     + ", ".join(m["name"] for m in doc["measures"][:6]),
            "table": f"{doc['data_need']['shape']}: " + ", ".join(doc["data_need"]["columns"][:6]),
        })
    return out


# ---------------------------------------------------------------------------
# Rules that only validate or flag
# ---------------------------------------------------------------------------


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


def spelling_flags(question: str, entities: list[Entity]) -> list[Issue]:
    """Names in the reading that the question spelled differently.

    A misspelled place or person read as the real one must be said, not silently
    fixed. A nickname or short form is a prefix of the real name, not a misspelling,
    and is left alone.
    """
    asked = set(_words(question))
    issues = []
    for entity in entities:
        for token in _words(entity.name):
            if len(token) < 4 or token in asked or any(token.startswith(w) or w.startswith(token) for w in asked if len(w) >= 3):
                continue
            close = difflib.get_close_matches(token, [w for w in asked if len(w) >= 4], n=1, cutoff=0.75)
            if close:
                issues.append(Issue(kind="typo", source="rule",
                                    message=f"I read “{close[0]}” as “{entity.name}”.",
                                    options=[entity.name]))
                break
    return issues


def validate(item: Interpretation, question: str, *, today: date | None = None,
             playbooks: dict | None = None) -> Interpretation:
    """Validate and flag. Never changes what the question means."""
    today = today or _today()
    playbooks = playbooks or load_all()
    data = item.model_dump()
    if data["category"] not in playbooks:
        data["category"] = "_generic"
    time = data["time"]
    if time["start"] and time["end"] and time["start"] > time["end"]:
        time["start"], time["end"] = time["end"], time["start"]
    issues = [Issue(**i) for i in data["issues"]]
    kinds = {i.kind for i in issues}
    if time["start"] and time["start"] > today and "forecast" not in kinds:
        issues.append(Issue(kind="forecast", source="rule",
                            message=f"This asks about {time['chosen']}, which has not happened yet, so no data "
                                    "exists for it. I can show what has been observed so far."))
    for message in sanity_flags(question):
        if "nonexistent" not in {i.kind for i in issues}:
            issues.append(Issue(kind="nonexistent", source="rule", message=message[:320]))
    for entity in item.entities:
        if entity.status == "nonexistent" and "nonexistent" not in {i.kind for i in issues} \
                and "impossible" not in {i.kind for i in issues}:
            issues.append(Issue(kind="nonexistent", source="rule",
                                message=f"“{entity.name}” does not exist" + (f": {entity.note}" if entity.note else ".")))
    if "typo" not in {i.kind for i in issues}:
        issues.extend(spelling_flags(question, item.entities))
    data["issues"] = [i.model_dump() for i in issues[:6]]
    return Interpretation.model_validate(data)


def blocking(item: Interpretation) -> list[Issue]:
    """Issues that stop sourcing: the thing asked about cannot be looked up as asked."""
    return [i for i in item.issues if i.kind in ("nonexistent", "impossible", "forecast", "premise")]


def interpret(client, question: str, *, previous: dict | None = None, today: date | None = None,
              correction: str | None = None) -> Interpretation:
    """One LLM call, then validation. Raises ProviderError when no model is available."""
    question = " ".join(str(question).split())
    if not question:
        raise ValueError("question must not be empty")
    if client is None:
        raise ProviderError("No model configured.")
    today = today or _today()
    payload = {"question": question, "today": today.isoformat(), "areas": summaries(),
               "shapes": list(SHAPES)}
    if previous:
        payload["previous"] = {k: previous.get(k) for k in ("question", "restatement", "category", "entities",
                                                             "measure", "time") if k in previous}
    if correction:
        payload["correction"] = correction[:300]
    item = structured(client, Interpretation, INSTRUCTION + (
        " 'correction' is the person's own fix to an earlier reading: follow it." if correction else ""),
        payload, 900)
    return validate(item, question, today=today)
