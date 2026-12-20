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

from pydantic import Field, model_validator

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


def _coerce_fields(data, *, strs: dict[str, int] = (), lists: dict[str, int] = ()):
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for k, limit in dict(strs).items():
        if k in out:
            if out[k] is None:
                out[k] = ""
            elif isinstance(out[k], str) and len(out[k]) > limit:
                out[k] = out[k][:limit].rstrip()
    for k, limit in dict(lists).items():
        if isinstance(out.get(k), list) and len(out[k]) > limit:
            out[k] = out[k][:limit]
    return out


class Entity(Model):
    name: str = Field(min_length=1, max_length=120)
    kind: EntityKind
    status: Literal["real", "unknown", "nonexistent"]
    named: bool = Field(True, description="true if the question names it (even misspelled); false if inferred")
    note: str = Field("", max_length=240)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return _coerce_fields(data, strs={"name": 120, "note": 240})


class Issue(Model):
    kind: IssueKind
    message: str = Field(min_length=3, max_length=320)
    options: list[str] = Field(default_factory=list, max_length=4)
    stop: bool = Field(False, description="true only when the question cannot be answered until the person chooses")
    source: Literal["model", "rule"] = "model"

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return _coerce_fields(data, strs={"message": 320}, lists={"options": 4})


def _parse_date(value, *, end: bool = False):
    if value is None or isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s[:10]):
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}-\d{2}", s):
        y, m = int(s[:4]), int(s[5:7])
        try:
            return date(y, m, 28 if end and m == 2 else (30 if end and m in (4, 6, 9, 11) else (31 if end else 1)))
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}", s):
        try:
            return date(int(s), 12, 31) if end else date(int(s), 1, 1)
        except ValueError:
            return None
    return None


class TimeScope(Model):
    asked: str = Field("", max_length=80, description="the time the question names, verbatim meaning; empty if none")
    chosen: str = Field(min_length=1, max_length=80, description="the window used; equals asked, or a sensible default")
    default_used: bool
    start: date | None = None
    end: date | None = None

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        out = _coerce_fields(data, strs={"asked": 80, "chosen": 80})
        if isinstance(out, dict):
            if "start" in out:
                out["start"] = _parse_date(out["start"], end=False)
            if "end" in out:
                out["end"] = _parse_date(out["end"], end=True)
        return out


class Need(Model):
    row: str = Field(min_length=1, max_length=80, description="one row per what")
    columns: list[str] = Field(min_length=2, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return _coerce_fields(data, strs={"row": 80}, lists={"columns": 10})


class Fact(Model):
    thing: str = Field("", max_length=120, description="the one thing this fact is about; '' when the measure has no single subject")
    measure: str = Field(min_length=1, max_length=120)
    period: str = Field("", max_length=80)
    unit: str = Field("", max_length=40)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return _coerce_fields(data, strs={"thing": 120, "measure": 120, "period": 80, "unit": 40})


class Interpretation(Model):
    restatement: str = Field(min_length=5, max_length=300)
    category: str = Field(min_length=1, max_length=40)
    depth: Depth
    entities: list[Entity] = Field(default_factory=list, max_length=6)
    measure: str = Field("", max_length=120)
    unit: str | None = Field(None, max_length=40)
    time: TimeScope
    comparison: Comparison
    direction: Literal["highest", "lowest"] | None = None
    shape: Shape
    issues: list[Issue] = Field(default_factory=list, max_length=6)
    need: Need
    facts: list[Fact] = Field(default_factory=list, max_length=6,
                              description="the separate facts the answer needs: one per thing per measure")
    topic: str = Field("", max_length=120, description="likely title of a reference article or dataset holding the answer")

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        return _coerce_fields(
            data,
            strs={"restatement": 300, "category": 40, "measure": 120, "topic": 120},
            lists={"entities": 6, "issues": 6, "facts": 6},
        )


INSTRUCTION = (
    "You read questions for a statistics app before any data is looked up. Understand what the person "
    "means, like a careful analyst, then describe it. restatement: one plain sentence of what will be "
    "answered, naming the measure, the entities and the time window. category: the one area id from "
    "'areas' for the area of life the question is about, even when that area's usual table looks "
    "different ('_generic' only if no area fits). entities: the real-world things "
    "named or clearly implied, each with kind and status: 'real' if you know it exists, 'nonexistent' if "
    "it cannot exist (an invented country, a currency that does not exist, a work that was never made), "
    "'unknown' if you cannot tell; named: true when the question itself names it (even misspelled), false "
    "when you inferred it (a likely answer, a league or body the question did not mention). Never put "
    "likely answers in entities. measure: what is counted or measured, in plain words; unit if obvious. "
    "time: asked = the window the question names ('' if none); chosen = the window to use; when none is "
    "named choose a sensible default for the area and set default_used true; start/end as ISO dates when "
    "they can be pinned, using 'today'. 'this season' / 'last season' mean the season in progress on "
    "'today' (see 'seasons_in_progress', computed from the calendar; trust it over your memory) / the "
    "one before it; seasons spanning two years are named by both years. comparison: lookup (one value), rank (who is top), versus (two or "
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
    "a missing time window is not ambiguous, choose a default instead; a missing place or scope is not ambiguous "
    "either: choose the widest sensible default, the world, or the United States for a national statistic, and say "
    "which in the message with stop false), premise (the question assumes "
    "something false). Nicknames and short forms are not typos. stop: true only when the question is "
    "broken and cannot be answered until the person chooses: the asked thing does not exist or cannot "
    "be measured, or a word looks like a slip for a different name or word (an unknown acronym, a "
    "league, body or time word that does not fit) so that guessing would change what is asked. Never "
    "silently replace such a word in the restatement: flag it as typo with stop true and the likely "
    "intended words as options. For mild ambiguity set stop false: pick the most common meaning, say "
    "which in the message, and list the other readings as options. Usually there are no issues. Give up to 3 real "
    "options people most likely meant. Each option, for every kind of issue, is a short complete question or name (under 8 words) that can be "
    "answered as it stands: 'Kenya vs Uganda life expectancy', never an instruction to choose such as 'ask about a real country' or "
    "'use a different year'. Keep each message under 25 words and do not repeat the options in it. facts: the separate facts the answer needs, each a thing, a "
    "measure, a period and a unit: a comparison of two things is two facts, a trend is one fact per thing over "
    "the window, a relationship is one fact per measure. need: only for matching a stored dataset: row = one "
    "row per what, columns = the columns it needs (measure included). topic: the likely title of an encyclopedia article "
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


# Words that say which end of a ranking is wanted, not what is measured.
DIRECTION_WORDS = {"highest", "lowest", "most", "least", "largest", "smallest", "biggest", "top", "bottom",
                   "best", "worst", "maximum", "minimum", "max", "min", "greatest", "fewest", "hottest",
                   "coldest", "longest", "shortest", "richest", "poorest", "fastest", "slowest"}


# Words that point at an unnamed thing rather than name one.
FILLER = {"any", "every", "all", "each", "which", "what", "some", "one", "the", "a", "an", "unnamed",
          "unknown", "target", "given", "particular", "specific"}


def row_head(row: str) -> str:
    """The head noun of a row phrase, singular: 'club' in 'Premier League clubs, by goals'."""
    words = _words(re.split(r"[,(:;]|\bper\b|\bby\b|\bwith\b|\bin\b|\bof\b|\branked\b|\bfor\b",
                            (row or "").lower())[0])
    return _singular(words[-1]) if words else ""


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


TIME_WORDS = set(
    "january february march april june july august september october november december sept "
    "monday tuesday wednesday thursday friday saturday sunday today yesterday tomorrow tonight week weeks "
    "weekend weekends month months year years decade decades century season seasons quarter quarters "
    "annual annually daily weekly monthly yearly since last past next recent recently current currently "
    "latest previous summer winter spring autumn morning evening night half fiscal".split())


def no_silent_repair(data: dict, question: str, *, corrected: bool = False) -> list[dict]:
    """Two checks that the reading did not quietly change the question:
    - its time words must be the question's own: a time word that only looks like one the
      question wrote (a near-spelling) was swapped in, so ask;
    - a reading that leans on something the question never names, while also doubting what
      a word means, has guessed the meaning: ask instead of answering the guess."""
    issues = data["issues"]
    asked_words = set(_words(question))
    swapped = []
    for word in _words(data["time"]["asked"] or ""):
        if word in asked_words or word.isdigit() or len(word) < 4 or word not in TIME_WORDS:
            continue
        near = sorted(((difflib.SequenceMatcher(None, a, word).ratio(), a) for a in asked_words if len(a) >= 4),
                      reverse=True)
        if near and near[0][0] >= 0.6:
            swapped.append((near[0][1], word, near[0][0]))
    for wrote, read, ratio in swapped:
        if ratio >= 0.75 or corrected:   # a plain misspelling, or the person already chose: say so
            issues.append({"kind": "typo", "source": "rule", "stop": False, "options": [],
                           "message": f"Read “{wrote}” as “{read}”."})
        else:               # a different word: guessing would change the question
            issues.append({"kind": "typo", "source": "rule", "stop": True,
                           "message": f"You wrote “{wrote}”; I would be guessing that you meant “{read}”.",
                           "options": [data["time"]["asked"], "as of today"]})
    inferred = [e for e in data["entities"] if not e["named"]]
    if inferred and not corrected:   # after the person's own correction, their choice stands
        for issue in issues:
            if issue["kind"] in ("typo", "ambiguous") and issue["options"]:
                issue["stop"] = True
    return issues


def mentioned(name: str, question: str) -> bool:
    """Whether the question itself names this thing: a word, a prefix, a close spelling,
    or its initials (an abbreviation)."""
    asked = [w for w in _words(question) if len(w) >= 2]
    words = [w for w in _words(name) if len(w) >= 2]
    if not words:
        return False
    initials = "".join(w[0] for w in _words(name))
    if len(initials) >= 2 and initials in asked:
        return True

    def said(word: str) -> bool:
        for a in asked:
            if a == word or (len(a) >= 3 and (word.startswith(a) or a.startswith(word))):
                return True
            if len(a) >= 4 and len(word) >= 4 and difflib.SequenceMatcher(None, a, word).ratio() >= 0.75:
                return True
        return False
    # Most of the name must be the question's own words; one shared word is not naming it.
    return sum(said(w) for w in words) * 2 >= len(words)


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


def validate(item: Interpretation, question: str, *, today: date | None = None, corrected: bool = False,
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
    # "Named" is checked against the question's own words: a thing the question never
    # mentions is the model's inference, shown as such and never used to filter data.
    # The kind of row asked about ("country", "team") is the table's row, not a named thing.
    # So is the thing being sought ("the hottest country", "country (unknown)"): the row kind
    # plus only direction words or a bracketed placeholder.
    # The row kind is the row phrase's head noun ("club" in "league club"), so a named
    # league or body inside the row phrase stays a named thing.
    head = row_head(data["need"]["row"])
    row_kind = {head} if head else set()
    measure_words = {_singular(w) for w in _words(data["measure"] or "")}

    def sought(name: str) -> bool:
        words = {_singular(w) for w in _words(name)}
        rest = words - row_kind
        if words and measure_words and words <= measure_words:
            return True   # the measure itself, not a thing named
        return words <= row_kind or (bool(words & row_kind) and ("(" in name or rest <= DIRECTION_WORDS | FILLER))
    data["entities"] = [e for e in data["entities"] if not sought(e["name"])]
    for entity in data["entities"]:
        entity["named"] = mentioned(entity["name"], question)
    # Ranking two or more named things against each other is a comparison of those things.
    if data["comparison"] == "rank" and sum(e["named"] and e["status"] != "nonexistent"
                                            for e in data["entities"]) >= 2 \
            and len({e["kind"] for e in data["entities"] if e["named"]}) == 1:
        data["comparison"] = "versus"
    data["issues"] = [i.model_dump() for i in issues]
    issues = [Issue(**i) for i in no_silent_repair(data, question, corrected=corrected)]
    row = re.sub(r"^\s*(one\s+)?rows?\s+per\s+", "", data["need"]["row"], flags=re.I).strip()
    data["need"]["row"] = row or data["need"]["row"]
    data["issues"] = [i.model_dump() for i in issues[:6]]
    return Interpretation.model_validate(data)


def blocking(item: Interpretation) -> list[Issue]:
    """Issues that stop sourcing: the thing asked about cannot be looked up as asked."""
    # A slip or ambiguity that has a likely reading is answered with that reading and stated as an
    # assumption (054); only a question with no reasonable default stops.
    return [i for i in item.issues if i.kind in ("nonexistent", "impossible", "forecast")
            # Owner (054, 088): answer with the default and state it. Only a slip the rules caught still stops.
            or (i.stop and i.kind == "typo" and (i.message.startswith("You wrote")       # a swapped time word
                                                 or (i.source == "model" and len(i.options) >= 2)))]


def seasons_in_progress(today: date) -> dict:
    """Which season each league calendar the catalogue knows is in on 'today', computed by
    the sports calendar, so 'this season' is never guessed."""
    from sources.sports import current
    out = {}
    for league, spans in (("NBA", True), ("NHL", True), ("NFL", False), ("MLB", False),
                          ("European football", True)):
        y = current(league if league != "European football" else "EPL")
        out[league] = f"{y}-{(y + 1) % 100:02d}" if spans else str(y)
    return out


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
               "shapes": list(SHAPES), "seasons_in_progress": seasons_in_progress(today)}
    if previous:
        payload["previous"] = {k: previous.get(k) for k in ("question", "restatement", "category", "entities",
                                                             "measure", "time") if k in previous}
    if correction:
        payload["correction"] = correction[:300]
    item = structured(client, Interpretation, INSTRUCTION + (
        " 'correction' is the person's own fix to an earlier reading: follow it." if correction else ""),
        payload, 900)
    return validate(item, question, today=today, corrected=bool(correction))
