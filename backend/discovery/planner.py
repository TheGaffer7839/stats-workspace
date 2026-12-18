"""Rule-first discovery planner: plan the search before any search runs.

plan(question) answers "what table would answer this, where does that kind
of table live, how do I find it, and what do I try when the first place
fails?" without touching the network:

    {
      "area":         "sports",                 # playbook area id
      "label":        "Sports",                 # human label
      "data_need": {
        "entities":   ["LeBron James", ...],    # what the table is about
        "measures":   ["points per game", ...], # what is measured
        "window":     "past 3 seasons",         # time window ("" if open)
        "shape":      "over time",              # one of the five shapes
        "columns":    ["player", "season", ...] # ideal table columns
      },
      "queries":      [...],                    # table-finding search queries
      "source_types": [...],                    # ranked source TYPES (strings)
      "sources":      [...],                    # same ranking, with examples
      "fallbacks":    [...],                    # what to try when a source fails
      "flags":        [...]                     # sanity warnings (e.g. fake currencies)
    }

The five required keys (area, data_need, queries, source_types, fallbacks)
are always present; "label", "sources" and "flags" are documented extras:
sources carries the ranked source detail the /discover page consumes (ops
024), flags carries sanity warnings such as "there is no such currency as
the Chinese euro" (ops 023 must-pass).

Routing and extraction are deterministic rules over the playbooks. An LLM
may fill gaps (unknown area, empty extraction) but its output is validated
against the exact structure below and discarded whole on any mismatch;
rule-detected flags are never overridden.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError, field_validator

from .playbook import SHAPES, PlaybookError, load_all

# --------------------------------------------------------------------------
# sanity flags (rule knowledge; the LLM never gets to clear these)
# --------------------------------------------------------------------------

_CURRENCY_WORDS = {
    "euro", "euros", "dollar", "dollars", "yen", "yuan", "renminbi", "pound",
    "pounds", "sterling", "franc", "francs", "rupee", "rupees", "peso",
    "pesos", "real", "reais", "rand", "won", "krone", "krona", "rupiah",
    "ringgit", "baht", "dinar", "dirham", "riyal", "shekel", "lira", "forint",
    "koruna", "krona", "lev", "lek", "denar", "tugrik", "drachma", "guilder",
}

# The eurozone is a closed, well-known list, so "adjective + euro" outside
# it is safe to flag. Other currencies have many legitimate users and are
# only flagged via the curated pairs below.
_EUROZONE_ADJECTIVES = {
    "austrian", "belgian", "croatian", "cypriot", "estonian", "finnish",
    "french", "german", "greek", "irish", "italian", "latvian", "lithuanian",
    "luxembourgish", "maltese", "dutch", "portuguese", "slovak", "slovenian",
    "spanish", "european", "eurozone", "eu",
}

_IMPOSSIBLE_CURRENCIES = (
    # (adjective, currency noun, explanation)
    ("chinese", "euro",
     "There is no such currency as the 'Chinese euro'. The euro is used by "
     "the eurozone (20 EU countries including Germany, France, Italy, Spain "
     "and Ireland); China's currency is the renminbi (yuan, CNY)."),
)

_ADJECTIVE_BEFORE_CURRENCY = re.compile(
    r"\b([a-z]+)[ \t]+(euro|euros|dollar|dollars|pound|pounds|sterling|yen|yuan|franc|francs|rupee|rupees|peso|pesos|rand|won|lira|dinar|dirham|riyal|shekel|forint|koruna|krone|krona)\b",
    re.I,
)


# Nationality adjectives worth checking against the eurozone. Anything else
# before "euro" (determiners, verbs, quantifiers) is left alone: flagging
# "bring euros" would be worse than missing an exotic coinage.
_NATIONALITY_ADJECTIVES = _EUROZONE_ADJECTIVES | {
    "american", "british", "japanese", "chinese", "russian", "indian",
    "swiss", "canadian", "australian", "brazilian", "mexican",
    "south african", "swedish", "norwegian", "danish", "polish", "czech",
    "hungarian", "romanian", "bulgarian", "turkish", "ukrainian", "thai",
    "vietnamese", "indonesian", "malaysian", "singaporean", "new zealand",
    "icelandic", "argentinian", "colombian", "chilean", "peruvian",
    "nigerian", "kenyan", "ethiopian", "moroccan", "egyptian", "saudi",
    "emirati", "qatari", "israeli", "lebanese", "syrian", "iraqi",
    "iranian", "pakistani", "bangladeshi", "nepalese",
    "filipino", "mongolian", "kazakh", "african",
}


def sanity_flags(question: str) -> list[str]:
    """Flag questions that name things which cannot exist. Flags, never repairs."""
    flags = []
    text = question.lower()
    for adjective, currency, explanation in _IMPOSSIBLE_CURRENCIES:
        if re.search(rf"\b{re.escape(adjective)}[\s-]+(?:the[\s-]+)?{currency}s?\b", text):
            flags.append(explanation)
    if not flags:
        for match in _ADJECTIVE_BEFORE_CURRENCY.finditer(text):
            adjective, currency = match.group(1), match.group(2)
            if currency in ("euro", "euros") and adjective in _NATIONALITY_ADJECTIVES \
                    and adjective not in _EUROZONE_ADJECTIVES:
                flags.append(
                    f"There is no '{adjective} {currency}': the euro is the "
                    "currency of the eurozone, and that country is not in it. "
                    "Flagging instead of guessing which currency was meant."
                )
                break
    return flags


# --------------------------------------------------------------------------
# area routing
# --------------------------------------------------------------------------

_ROUTER_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that",
    "this", "these", "those", "of", "in", "on", "at", "to", "for", "from",
    "with", "without", "by", "as", "is", "are", "was", "were", "be", "been",
    "do", "does", "did", "can", "could", "should", "would", "will", "shall",
    "may", "might", "must", "i", "you", "we", "they", "he", "she", "it",
    "its", "my", "your", "our", "their", "what", "which", "who", "whom",
    "whose", "when", "where", "why", "how", "much", "many", "most", "more",
    "less", "least", "best", "better", "worse", "worst", "over", "past",
    "last", "next", "there", "here", "up", "down", "out", "so", "too",
    "very", "just", "about", "after", "before", "between", "into", "per",
    "vs", "versus", "plus", "any", "some", "all", "both", "each", "every",
    "right", "now", "well", "still", "today", "currently", "recently",
    "average", "compared", "compare", "comparison", "difference", "share",
    "ratio", "total", "has", "have", "had", "been", "being", "does",
}

_WORD_RE = re.compile(r"[a-z0-9']+", re.I)


def _content_words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text) if w.lower() not in _ROUTER_STOPWORDS and len(w) > 2]


def _score_area(question_lower: str, doc: dict) -> tuple[int, int]:
    """(total score, keyword-only score) — the pair breaks ties deterministically
    towards areas with actual subject-matter keywords."""
    keyword_score = 0
    for keyword in doc.get("keywords", []):
        kw = keyword.lower()
        if " " in kw:
            if kw in question_lower:  # phrase match
                keyword_score += 2 * len(kw.split())
        else:
            if re.search(rf"\b{re.escape(kw)}s?\b", question_lower):
                keyword_score += len(kw.split()) + 1
    # Typical-question overlap: real wording routes real wording.
    overlap = 0
    q_tokens = set(_content_words(question_lower))
    for typical in doc.get("typical_questions", []):
        shared = q_tokens & set(_content_words(typical))
        if shared:
            overlap += min(len(shared), 4)
    return keyword_score + overlap, keyword_score


def route_area(question: str, playbooks: dict) -> str:
    """Deterministic area routing; '_generic' when nothing matches."""
    lowered = question.lower()
    best_area, best_score = "_generic", (0, 0)
    for area, doc in playbooks.items():
        if area == "_generic":
            continue
        score = _score_area(lowered, doc)
        if score > best_score:
            best_area, best_score = area, score
    return best_area


# --------------------------------------------------------------------------
# entity / measure / window / shape extraction
# --------------------------------------------------------------------------

_NAME_CHUNK = re.compile(
    r"(?:\b[A-Z][\w'.-]*\b[ \t]+)*\b[A-Z][\w'.-]*\b"
)
_CONTRACTION = re.compile(r"'(?:s|re|ll|ve|t|m|d)\b", re.I)
# Sentence-opening question words that can glue themselves to the first real
# proper noun ("Is Claude premium ..." must not yield the entity "Is Claude").
_QUESTION_STARTERS = {
    "is", "are", "was", "were", "do", "does", "did", "can", "could",
    "should", "would", "has", "have", "had", "what", "which",
    "who", "when", "where", "why", "how",
}


def _is_stop_word(word: str) -> bool:
    bare = _CONTRACTION.sub("", word).lower()
    return bare in _ROUTER_STOPWORDS or bare in {"what", "which", "who", "when", "where", "why", "how"}


def extract_entities(question: str, doc: dict) -> list[str]:
    """Proper-noun chunks from the question, plus playbook entity names hit."""
    entities = []
    for match in _NAME_CHUNK.finditer(question):
        chunk = " ".join(match.group(0).split())
        words = chunk.split()
        if len(words) == 1 and _is_stop_word(words[0]):
            continue
        if all(_is_stop_word(w) for w in words):
            continue
        if len(words) > 1 and _CONTRACTION.sub("", words[0]).lower() in _QUESTION_STARTERS:
            words = words[1:]
            chunk = " ".join(words)
            if not chunk:
                continue
        if chunk.lower() not in [e.lower() for e in entities]:
            entities.append(chunk)
    lowered = question.lower()
    for entity in doc.get("entities", []):
        name = entity["name"]
        if re.search(rf"\b{re.escape(name.lower())}\b", lowered):
            if name.lower() not in [e.lower() for e in entities]:
                entities.append(name)
    return entities


_MEASURE_TOKEN = re.compile(r"[\w%']+")


_CURRENCY_CANONICAL = {
    "euro": "euro", "euros": "euro",
    "dollar": "dollar", "dollars": "dollar",
    "pound": "pound", "pounds": "pound",
    "sterling": "sterling", "yen": "yen",
    "yuan": "yuan", "renminbi": "yuan",
    "franc": "franc", "francs": "franc",
    "rupee": "rupee", "rupees": "rupee",
    "peso": "peso", "pesos": "peso",
    "rand": "rand", "won": "won", "lira": "lira",
    "dinar": "dinar", "dirham": "dirham", "riyal": "riyal",
    "shekel": "shekel", "forint": "forint",
    "koruna": "koruna", "krona": "krona", "krone": "krone",
}


def extract_currency_entities(question: str) -> list[str]:
    """Currency names mentioned in the question, in order of appearance.

    Currencies are a closed, well-known word list, so this is safe without
    an LLM: it turns 'pound vs euro' into two searchable entities."""
    found = []
    for match in re.finditer(
            r"\b(" + "|".join(sorted(_CURRENCY_CANONICAL, key=len, reverse=True)) + r")\b",
            question.lower()):
        name = _CURRENCY_CANONICAL[match.group(1)]
        if name not in found:
            found.append(name)
    return found


def extract_measures(question: str, doc: dict) -> list[str]:
    lowered = question.lower()
    found = []
    for measure in doc.get("measures", []):
        name = measure["name"].lower()
        unit = str(measure.get("unit", "")).lower()
        tokens = [t for t in _MEASURE_TOKEN.findall(name) if t not in _ROUTER_STOPWORDS and len(t) > 3]
        hit = name in lowered
        if not hit and unit and len(unit) > 2 and unit in lowered:
            hit = True
        if not hit and tokens:
            # All significant tokens, or any stem match ("employs" ~ "employment").
            if all(t in lowered for t in tokens):
                hit = True
            elif any(t[:6] in lowered for t in tokens if len(t) >= 6):
                hit = True
        if hit and measure["name"] not in found:
            found.append(measure["name"])
    return found


_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
    "twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100,
}

_WINDOW_PATTERNS = (
    (re.compile(r"\b(?:past|last|previous|these last|recent)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty|fifty|hundred)\s+(seasons?|years?|months?|weeks?|days?|games?|matches?|quarters?|editions?|decades?)\b", re.I),
     lambda m: f"past {_word_num(m.group(1))} {m.group(2).lower()}"),
    (re.compile(r"\b(\d{4})\s*(?:-|–|/|to)\s*(\d{2,4})\b"),
     lambda m: f"{m.group(1)}-{m.group(2)}"),
    (re.compile(r"\bsince\s+(\d{4})\b", re.I), lambda m: f"since {m.group(1)}"),
    (re.compile(r"\bin\s+(\d{4})\b"), lambda m: f"in {m.group(1)}"),
    (re.compile(r"\b(?:in the\s+)?(?:last|past)\s+(decade|year|month|week|day|summer|winter|spring|autumn|fall)\b", re.I),
     lambda m: f"last {m.group(1).lower()}"),
    (re.compile(r"\b(?:a|one|two|three)\s+(year|month|week|day|decade)\s+ago\b", re.I),
     lambda m: f"a {m.group(1).lower()} ago"),
    (re.compile(r"\b(?:right now|currently|today|nowadays|these days|at present|current)\b", re.I),
     lambda m: "current"),
)


def _word_num(word: str) -> str:
    return str(_WORD_NUMBERS.get(word.lower(), word))


def extract_window(question: str) -> str:
    for pattern, render in _WINDOW_PATTERNS:
        match = pattern.search(question)
        if match:
            return render(match)
    return ""


_SHAPE_TIME = re.compile(
    r"\b(?:over time|trend|by (?:year|season|month|quarter|decade|day|week)|"
    r"since \d{4}|past \d+|last \d+|histor(?:y|ical)|evolution of|"
    r"change[sd]? (?:over|since)|per season|year by year|"
    r"\d+\s+(?:year|decade|month|week|day)s?\s+ago)\b", re.I)
_SHAPE_COMPARE = re.compile(
    r"\b(?:vs\.?|versus|better|worse|best|worst|more|less|fewer|compared?|"
    r"comparison|rank(?:ing|ed)?|top \d+|highest|lowest|most|least|"
    r"strong(?:est)?|weak(?:est)?|doing well|doing badly|cheapest|"
    r"richest|largest|smallest|fastest|slowest|expensive|popular)\b", re.I)
_SHAPE_COUNT = re.compile(
    r"\b(?:how many|number of|counts?|total of|per country|by country|"
    r"by category|by type|distribution|breakdown|share of|percent|percentage)\b", re.I)
_SHAPE_EVENT = re.compile(
    r"\b(?:when did|when was|what happened|timeline|history of|who won|"
    r"which team won|result(?:s)? of|score in|winner of|held in|took place)\b", re.I)
_SHAPE_ATTRS = re.compile(
    r"\b(?:specs|specifications|features|attributes|profile|price of|cost of|"
    r"how much does|how much is|how much are|what are the|details of|"
    r"facts about|how big|how tall|how long|how heavy)\b", re.I)


def infer_shape(question: str, doc: dict) -> str:
    has_time = bool(_SHAPE_TIME.search(question))
    has_compare = bool(_SHAPE_COMPARE.search(question))
    if has_time:
        # A comparison across a window still needs per-period rows: over time.
        return "over time"
    if _SHAPE_COUNT.search(question):
        return "counts by category"
    if _SHAPE_EVENT.search(question):
        return "events"
    if has_compare:
        return "rankings"
    if _SHAPE_ATTRS.search(question):
        return "entities with attributes"
    return doc["data_need"]["shape"]


# --------------------------------------------------------------------------
# query building
# --------------------------------------------------------------------------


def _render(template: str, ctx: dict):
    """Fill {placeholders}; return None when a needed value is missing or empty."""
    out = template
    for key in re.findall(r"\{(\w+)\}", template):
        value = str(ctx.get(key, "")).strip()
        if not value:
            return None
        out = out.replace("{" + key + "}", value)
    return re.sub(r"\s+", " ", out).strip()


def build_queries(question: str, doc: dict, entities: list[str], measures: list[str],
                  window: str, matched_measures: list[str] | None = None) -> list[str]:
    primary = doc.get("primary_entity", "")
    if doc["area"] == "_generic":
        # Generic questions have no fixed subject: hunt by the question's own
        # content words instead of a playbook entity.
        entity = " ".join(_content_words(question)[:4]) or (entities[0] if entities else primary)
    else:
        entity = entities[0] if entities else primary
    ctx = {
        "entity": entity,
        "entities": " and ".join(entities[:2]) if entities else entity,
        "measure": measures[0] if measures else "",
        "measures": ", ".join(measures[:3]),
        "window": window,
        "area": doc["label"],
    }
    filled = []
    matched = [m.lower() for m in (matched_measures or [])]
    q_tokens = {t for t in re.findall(r"[a-z]+", question.lower())
                if t not in _ROUTER_STOPWORDS and len(t) > 3}
    q_stems = {t[:6] for t in q_tokens}
    for entry in doc.get("query_patterns", []):
        rendered = _render(entry["pattern"], ctx)
        if rendered:
            # When the question itself named a measure, patterns driven by
            # that measure come first ("minimum wage ..." before "average salary ...").
            pattern = entry["pattern"].lower()
            measure_first = bool(matched) and (
                "{measure" in pattern or any(m in pattern for m in matched))
            # Patterns that reuse the question's own wording describe the
            # data need most directly, so they come first ("highest rated
            # board games ..." for a highest-rated-board-game question).
            p_tokens = [t for t in re.findall(r"[a-z]+", pattern)
                        if t not in _ROUTER_STOPWORDS and len(t) > 3]
            shared = sum(1 for t in p_tokens if t in q_tokens or t[:6] in q_stems)
            overlap_first = shared >= 2
            # Discovery questions ("what did X discover") must reach the
            # discoveries patterns before generic dataset patterns.
            discover_first = "discover" in question.lower() and "discover" in pattern
            filled.append((0 if (measure_first or overlap_first or discover_first) else 1,
                           rendered))
    filled.sort(key=lambda item: item[0])  # stable: keeps playbook order within groups
    queries = [rendered for _, rendered in filled]
    # A plain statistics-table query for the primary subject, when we have one.
    if entity:
        base = f"{entity} statistics table"
        if window:
            base = f"{entity} {window} statistics table"
        queries.append(base)
    seen, unique = set(), []
    for query in queries:
        key = query.lower()
        if key not in seen:
            seen.add(key)
            unique.append(query)
    return unique[:6]


# --------------------------------------------------------------------------
# LLM gap-fill (optional, strictly validated)
# --------------------------------------------------------------------------


class LlmDataNeed(BaseModel):
    entities: list[str]
    measures: list[str]
    window: str
    shape: str
    columns: list[str]

    @field_validator("shape")
    @classmethod
    def known_shape(cls, value: str) -> str:
        if value not in SHAPES:
            raise ValueError(f"shape must be one of {SHAPES}")
        return value


class LlmPlan(BaseModel):
    area: str
    data_need: LlmDataNeed
    queries: list[str]
    source_types: list[str]
    fallbacks: list[str]


_LLM_PROMPT = """You plan data searches for a statistics app. Reply with JSON only.

Required structure (exact keys):
{{
  "area": "<one of: {areas}>",
  "data_need": {{"entities": [...], "measures": [...], "window": "<time window or empty>",
                "shape": "<one of: {shapes}>", "columns": [...]}},
  "queries": ["<search queries that find TABLES of data, not opinion pages>"],
  "source_types": ["<kinds of places such tables live, ranked best first>"],
  "fallbacks": ["<what to try when the first kind of source fails>"]
}}

Question: {question}
"""


def _llm_gapfill(question: str, playbooks: dict, llm) -> dict | None:
    """Ask the LLM only when rules could not route or extract. Never raises."""
    try:
        prompt = _LLM_PROMPT.format(
            areas=", ".join(sorted(playbooks)), shapes=", ".join(SHAPES), question=question,
        )
        text = llm.complete([{"role": "user", "content": prompt}], max_tokens=700)
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-z]*\s*|\s*```$", "", text)
        raw = json.loads(text)
        item = LlmPlan.model_validate(raw)
        return item.model_dump()
    except Exception:
        # ProviderError, ValidationError, bad JSON: rules-only is the fallback.
        return None


# --------------------------------------------------------------------------
# the planner
# --------------------------------------------------------------------------


def plan(question: str, *, llm=None, playbooks: dict | None = None) -> dict:
    """Plan the data need and the search for a question. Deterministic rules
    first; an optional LLM (anything with .complete(messages, max_tokens))
    may fill gaps but is validated and discarded on any mismatch."""
    question = " ".join(str(question).split())
    if not question:
        raise ValueError("question must not be empty")
    playbooks = playbooks if playbooks is not None else load_all()
    if "_generic" not in playbooks:
        raise PlaybookError("playbooks must include _generic")

    flags = sanity_flags(question)
    area = route_area(question, playbooks)
    doc = playbooks.get(area) or playbooks["_generic"]

    entities = extract_entities(question, doc)
    if area == "money-currencies":
        # Currency names are a closed word list; naming them makes the pair
        # ("pound vs euro") searchable instead of losing it to "currency".
        lowered = [e.lower() for e in entities]
        entities = [c for c in extract_currency_entities(question) if c not in lowered] + entities
    matched_measures = extract_measures(question, doc)
    measures = matched_measures or [m["name"] for m in doc["measures"][:2]]
    window = extract_window(question)

    if area == "_generic" and llm is not None:
        filled = _llm_gapfill(question, playbooks, llm)
        if filled is not None:
            named = filled["area"] if filled["area"] in playbooks else None
            if named is not None:
                # The LLM named a known area: re-run the rules against it so
                # queries, sources and fallbacks stay playbook-grounded.
                doc = playbooks[named]
                area = named
                entities = entities or extract_entities(question, doc)
                matched_measures = extract_measures(question, doc)
                measures = matched_measures or [m["name"] for m in doc["measures"][:2]]
            else:
                # Unknown area: keep the validated LLM plan as the draft.
                need = filled["data_need"]
                return {
                    "area": "_generic",
                    "label": doc["label"],
                    "data_need": {
                        "entities": need["entities"] or entities,
                        "measures": need["measures"] or measures,
                        "window": need["window"] or window,
                        "shape": need["shape"],
                        "columns": need["columns"] or doc["data_need"]["columns"],
                    },
                    "queries": filled["queries"] or build_queries(question, doc, entities, measures, window, matched_measures),
                    "source_types": filled["source_types"],
                    "sources": [],
                    "fallbacks": filled["fallbacks"],
                    "flags": flags,
                }

    shape = infer_shape(question, doc)
    queries = build_queries(question, doc, entities, measures, window, matched_measures)
    ranked = sorted(doc["source_types"], key=lambda entry: entry["rank"])
    source_types = [entry["type"] for entry in ranked]
    sources = [
        {"rank": entry["rank"], "type": entry["type"],
         "examples": entry["examples"], "finds": entry["finds"]}
        for entry in ranked
    ]
    fallbacks = [
        f"{entry['when']} -> {entry['try']}" for entry in doc["fallbacks"]
    ]
    columns = [_render(column, {"entity": entities[0] if entities else doc["primary_entity"],
                                "measure": measures[0] if measures else ""})
               or column
               for column in doc["data_need"]["columns"]]

    return {
        "area": area,
        "label": doc["label"],
        "data_need": {
            "entities": entities,
            "measures": measures,
            "window": window,
            "shape": shape,
            "columns": columns,
        },
        "queries": queries,
        "source_types": source_types,
        "sources": sources,
        "fallbacks": fallbacks,
        "flags": flags,
    }