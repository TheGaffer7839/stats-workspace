"""Pick a catalogue entry for a free-text question.

Deterministic first: the four domains have narrow, checkable patterns, so a
matched question never needs a model. Only when no pattern matches does the
question go to the LLM as a structured choice over the entry list, and the
model's answer is validated by the same code that runs the fetch. A question
that fits no entry gets an honest fallback: Monid free search (data to look
up) or the user's own text entry (data they already have). The proposal only
pre-fills a parameter form; the user confirms or edits everything before a
fetch happens.
"""
from __future__ import annotations

import re
import calendar
from datetime import date, timedelta

from contract import Model
from llm.client import ProviderError, structured

import sources
from sources import list_entries
from .routes import route
from .intent import league_names
from .ranking import NAMES

CODE = re.compile(r"\b([A-Z]{3})\b")
YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
CURRENCY_NAMES = {
    "euro": "EUR", "dollar": "USD", "yen": "JPY", "pound": "GBP",
    "rupee": "INR", "franc": "CHF", "yuan": "CNY", "renminbi": "CNY",
}
FX_WORDS = re.compile(
    r"\b(exchange rate|currency|currencies|forex|\bfx\b|convert(ed|ion)?|"
    r"stronger|weaker|(?:per|a) (?:dollar|euro|yen|pound|rupee)|worth (?:in|against))\b",
    re.IGNORECASE,
)
# Distinguish currency rankings from named pairs.
RANKING_WORDS = re.compile(
    r"\b(which|what|best|top|strongest|weakest|rank(?:ing|ed)?|leaderboard)\b.{0,40}\bcurrenc(?:y|ies)\b"
    r"|\bcurrenc(?:y|ies)\b.{0,40}\b(doing (?:well|best|badly|worst)|performing|perform(?:ed)?|strongest|weakest|"
    r"best|worst|gain(?:ed|ing)?|leaderboard|rank(?:ing|ed)?)\b",
    re.IGNORECASE,
)
WEATHER_WORDS = re.compile(
    r"\b(weather|temperatures?|rain(?:ed|y|fall)?|snow(?:y|ed)?|hot|cold|warm|humid|"
    r"precipitation|degree|degrees|frozen|freeze|heat ?wave)\b", re.IGNORECASE
)
PAGEVIEW_WORDS = re.compile(r"\b(page ?views?|views|wikipedia|wiki)\b", re.IGNORECASE)
FOOTBALL_WORDS = re.compile(
    r"\b(premier league|\bepl\b|\bpl\b|soccer|football|pass share|possession)\b", re.IGNORECASE
)
SEASON = re.compile(r"\b(?:2015\s*[/–—-]\s*(?:20)?16|15[/–—-]16|2015\s+to\s+2016)\b", re.I)


def pinned_season(question: str) -> bool:
    return bool(SEASON.search(question)) and not ({int(y) for y in YEAR.findall(question)} - {2015, 2016})

PLACE = re.compile(r"\b(?:in|at|for)\s+[\"'“]?([A-Z][A-Za-z .'\-]{1,45})")

# Words that end a captured place or title run.
_STOP = {
    "the", "a", "an", "on", "at", "in", "of", "to", "for", "and", "or", "its",
    "his", "her", "their", "that", "this", "these", "those", "with", "by",
    "from", "how", "many", "much", "what", "which", "does", "do", "did", "is",
    "are", "was", "were", "has", "have", "had", "each", "per", "over", "under",
    "during", "last", "next", "since", "before", "after", "around", "about",
    "vs", "versus", "against", "compared", "compare", "than", "then", "when",
    "where", "while", "not", "but", "if", "so", "very", "really", "pageviews",
    "pageview", "wikipedia", "wiki", "views", "article", "month", "months", "year",
    "years", "day", "days", "summer", "summers", "winter", "winters",
    "spring", "autumn", "fall", "tonight", "today", "tomorrow",
    "morning", "evening", "night", "please", "give", "show", "tell",
    "need", "want", "data", "me", "i", "you", "get", "got", "receive", "received",
    *[m.lower() for m in calendar.month_name if m],
}


class SourceProposal(Model):
    entry_id: str | None
    params: dict = {}
    why: str = ""
    fallback: str = "none"  # none | monid | text
    matched: str = "rules"  # rules | model | none


def _dates(question: str, default_days: int = 365) -> tuple[date, date]:
    """The range the question names, unclamped. Clamping is per-domain."""
    today = sources._today()
    years = sorted({int(y) for y in YEAR.findall(question) if int(y) <= today.year})
    month_match = re.search(r"\b(last\s+)?(" + "|".join(calendar.month_name[1:]) + r")\b", question, re.I)
    if month_match and (month_match.group(1) or len(years) == 1):
        month = list(calendar.month_name).index(month_match.group(2).title())
        year = years[0] if years else today.year - (month >= today.month)
        if year < today.year or month <= today.month:
            return date(year, month, 1), min(date(year, month, calendar.monthrange(year, month)[1]), today)
    relative = re.search(r"\b(?:last|past|previous)\s+(\d{1,4}|a|one)\s+(day|week|month|year)s?\b", question, re.I)
    if not years and relative:
        count = min(1200, int(relative.group(1)) if relative.group(1).isdigit() else 1)
        count = max(1, count)
        unit = relative.group(2).lower()
        if unit in ("day", "week"):
            return today - timedelta(days=count * (7 if unit == "week" else 1)), today
        months = min(1200, count * (12 if unit == "year" else 1))
        year, month0 = divmod(today.year * 12 + today.month - 1 - months, 12)
        return date(year, month0 + 1, min(today.day, calendar.monthrange(year, month0 + 1)[1])), today
    if len(years) == 1:
        start, end = date(years[0], 1, 1), min(date(years[0], 12, 31), today)
    elif len(years) >= 2:
        start, end = date(years[0], 1, 1), min(date(years[-1], 12, 31), today)
    else:
        start, end = today - timedelta(days=default_days), today
    return start, end


def _clamp(start: date, end: date, max_days: int) -> tuple[date, date, bool]:
    if (end - start).days > max_days:
        return end - timedelta(days=max_days), end, True
    return start, end, False


def _clean(name: str) -> str:
    name = name.strip().strip("\"'“”")
    # Cut a captured run at the first stop word.
    words = name.split()
    kept = []
    for word in words:
        bare = word.strip(".,!?;:")
        if bare.lower() in _STOP:
            break
        kept.append(bare)
    name = " ".join(kept).strip(" .,!?;:")
    return "" if len(name) < 2 else name


def _currency_hits(q: str, low: str) -> list[str]:
    """Codes and common currency names, ordered by where they first appear."""
    hits: list[tuple[int, str]] = []
    for m in CODE.finditer(q):
        hits.append((m.start(), m.group(1)))
    for name, code in CURRENCY_NAMES.items():
        for m in re.finditer(rf"\b{name}s?\b", low):
            hits.append((m.start(), code))
    by_code: dict[str, int] = {}
    for pos, code in hits:
        by_code.setdefault(code, pos)
    return [code for code, pos in sorted(by_code.items(), key=lambda kv: kv[1])]


def _title(q: str, max_words: int = 6) -> str:
    """Best guess at a Wikipedia page title inside the question."""
    m = re.search(r"[\"“]([^\"”]{2,60})[\"”]", q) or re.search(r"'([^']{2,60})'", q)
    if m:
        return _clean(m.group(1))
    words = q.split()
    best = ""
    i = 0
    while i < len(words):
        w = words[i].strip(".,!?;:")
        if w and w[0].isupper() and w.isalpha() and w.lower() not in _STOP:
            run = [w]
            j = i + 1
            while j < len(words) and len(run) < max_words:
                nxt = words[j].strip(".,!?;:")
                if nxt.lower() in _STOP:
                    break
                run.append(nxt)
                j += 1
            candidate = _clean(" ".join(run))
            if len(candidate) > len(best):
                best = candidate
            i = max(j, i + 1)
        else:
            i += 1
    return best


def currency_mismatch(q):
    # Validate denomination against the same ISO metadata as the FX leaderboard.
    for code, label in NAMES.items():
        prefix, _, _ = label.lower().rpartition(" ")
        if not prefix:
            continue
        for word in CURRENCY_NAMES:
            if CURRENCY_NAMES[word] != code and re.search(r"\b"+re.escape(prefix)+" "+word+r"s?\b",q,re.I):
                return f"That currency label is inconsistent. Did you mean {label} ({code}) or {word} ({CURRENCY_NAMES[word]})?"
    return None


def fast_path(question: str, http=None) -> SourceProposal | None:
    q = question.strip()
    low = " " + q.lower() + " "

    codes = _currency_hits(q, low)
    if re.search(r"\b(predict|prediction|forecast|tomorrow|next week|next month|next year|will be)\b", q, re.I):
        return None
    pick = route(q, http)
    if pick:
        key, params = pick
        return SourceProposal(entry_id=key, params=params, why=sources.entries[key].description)
    # A topic keyword is not a data-source match. Reject obvious cross-domain
    # questions and other competitions/seasons rather than silently swap scope.
    if not re.search(r"\b(wikipedia|wiki)\b", q, re.I) and re.search(r"\b(youtube|tiktok|instagram|netflix|hotstar|world cup|champions league|IPL|la liga|bundesliga|serie a|ligue 1)\b", q, re.I):
        return None
    if len(codes) <= 1 and RANKING_WORDS.search(q):
        base = codes[0] if codes else "USD"
        return SourceProposal(
            entry_id="fx-ranking", params={"base": base},
            why=f"Ranking question; every ECB currency against the {base} over 1 month, 6 months and 1 year. Past moves, not advice.",
        )
    currency_pair = len(codes) >= 2 and bool(re.search(r"\b(vs\.?|versus|between|against|exchange|currency|currencies|forex)\b", q, re.I))
    if currency_mismatch(q):
        return None
    if re.search(r"\b(price|cost|subscription|membership|buy|rent|salary|stock|shares|market cap)\b", q, re.I) and not currency_pair and not re.search(r"\b(exchange rates?|forex|currency conversion)\b", q, re.I):
        return None
    if (FX_WORDS.search(q) and codes) or currency_pair or (len(codes) >= 2 and re.search(r"\b(to|vs|versus|against|exchange|rate)\b", q, re.I)):
        if codes:
            base, quote = (codes[0], codes[1]) if len(codes) >= 2 else (codes[0], "USD")
            if base == quote:
                base = "EUR"
            start, end, clamped = _clamp(*_dates(q), 1460)
            note = " (first named currency is the base)" if len(codes) == 1 else ""
            note += "; this endpoint serves at most ~4 years, so the range was capped" if clamped else ""
            return SourceProposal(
                entry_id="fx-frankfurter",
                params={"base": base, "quote": quote, "start": start, "end": end},
                why=f"Currency-rate question; using {base}/{quote}, {start} to {end}{note}.",
            )
    if WEATHER_WORDS.search(q) and not re.search(r"\b(wikipedia|wiki|pageviews|article)\b", q, re.I) and not FOOTBALL_WORDS.search(q) and not re.search(r"\b(forecast|tomorrow|next week|humidity|humid|delays?|flights?|people|attendance|accidents?|match|matches)\b", q, re.I):
        # This adapter has a single geographical location. Never answer a
        # cross-city comparison using a silently selected location.
        if re.search(r"\b(compare|versus|vs\.?|between|than)\b", q, re.I) and re.search(r"\b[A-Z][a-z]+\s+(?:and|vs\.?|versus|than)\s+[A-Z][a-z]+\b", q):
            return None
        place_m = PLACE.search(q)
        name = _clean(place_m.group(1)) if place_m else ""
        if not name:
            name = _title(q, max_words=3)
        if name:
            start, end, clamped = _clamp(*_dates(q), 364)
            note = "; the archive allows one year, so this uses the most recent year" if clamped else ""
            return SourceProposal(
                entry_id="weather-open-meteo",
                params={"place": name, "start": start, "end": end},
                why=f"Weather question about {name}, {start} to {end}{note}.",
            )
        # Weather words but no place: ask for one rather than guess a city.
        start, end, _ = _clamp(*_dates(q), 364)
        return SourceProposal(
            entry_id="weather-open-meteo",
            params={"start": start, "end": end},
            why=f"Weather question without a named place; pick a city or coordinates, {start} to {end}.",
        )

    if PAGEVIEW_WORDS.search(q) and (re.search(r"\b(wikipedia|wiki|article|pageviews|page views)\b", q, re.I) or re.search(r"""["“']""", q)):
        name = _title(q)
        if len(name) >= 2:
            start, end, clamped = _clamp(*_dates(q), 1825)
            note = "; the endpoint serves at most 60 months, so this uses the most recent 60" if clamped else ""
            return SourceProposal(
                entry_id="wikipedia-pageviews",
                params={"article": name,
                        "start": start.strftime("%Y-%m"), "end": end.strftime("%Y-%m")},
                why=f"Pageviews question about '{name}', {start:%Y-%m} to {end:%Y-%m}{note}.",
            )
        # Pageview words but no title: let the user fill it in.
        start, end, _ = _clamp(*_dates(q), 1825)
        return SourceProposal(
            entry_id="wikipedia-pageviews",
            params={"start": start.strftime("%Y-%m"), "end": end.strftime("%Y-%m")},
            why=f"Pageviews question with no recognizable article title; name the page, {start:%Y-%m} to {end:%Y-%m}.",
        )

    if pinned_season(q) and FOOTBALL_WORDS.search(q) and not WEATHER_WORDS.search(q) and re.search(r"\b(possession|pass share)\b", q, re.I) and re.search(r"\b(win|wins|winning|won|beat|opponent|opponents)\b", q, re.I):
        years = {int(y) for y in YEAR.findall(q)}
        # A general possession question or an explicit Premier League/pass
        # share query fits. A named club elsewhere does not establish scope.
        named = re.findall(r"\b[A-Z][a-z]+\b", q)
        names = [n for n in named if n.lower() not in _STOP and n not in ("Did", "Does", "Can", "Could", "Would", "Should", "Premier", "League", "Football", "Soccer", "Possession", "Pass")]
        if names and not re.search(r"\b(premier league|EPL)\b", q, re.I):
            return None
        if years - {2015, 2016}:
            return None
        return SourceProposal(
            entry_id="football-pl-2015-16", params={},
            why="Premier League possession/win question; using the pinned 2015/16 snapshot.",
        )
    return None


SELECT_INSTRUCTION = (
    "Pick the one catalogue entry that could answer this question with a single fetch, "
    "or none if no entry can. Copy the chosen entry_id exactly. params must fill only the "
    "entry's parameters, using their types; default dates to the last 12 months; never "
    "invent a place, currency, or page title the question does not name. "
    "If no entry fits: entry_id null, and set fallback to 'monid' when the question needs "
    "data not listed (web facts, current prices, news) or 'text' when it sounds like the "
    "user already has numbers they could paste. why: at most 25 words. Never invent data."
)


class _Model(Model):
    entry_id: str | None
    params: dict = {}
    why: str = ""
    fallback: str = "none"


def _fallback(question: str, hint: str = "none") -> str:
    if hint in ("monid", "text"):
        return hint
    if re.search(r"\b(price|cost|buy|cheap|subscribe|plan|news|latest|record|award)\b", question, re.IGNORECASE):
        return "monid"
    if re.search(r"\b(my|our|these|this is|here is|i took|recorded|measured)\b", question, re.IGNORECASE):
        return "text"
    return "monid"


def suggest(client, question: str, http=None) -> SourceProposal:
    if reason := currency_mismatch(question):
        return SourceProposal(entry_id=None,fallback="none",matched="none",why=reason)
    hit = fast_path(question, http)
    if hit is not None:
        return hit
    if league_names(question) and not PAGEVIEW_WORDS.search(question):
        return SourceProposal(entry_id=None,matched="none",fallback="monid",why="No matching league table for that measure or season.")
    if client is None:
        return SourceProposal(entry_id=None, fallback=_fallback(question),
                              why="No catalogue entry matches this question.", matched="none")
    # Catalogue examples are UI copy, never selection inputs.
    entries = [{k: v for k, v in item.items() if k != "example"} for item in list_entries()
               if item["id"] != "football-pl-2015-16" or pinned_season(question)]
    payload = {"question": question, "entries": entries}
    try:
        raw = structured(client, _Model, SELECT_INSTRUCTION, payload, 400)
    except ProviderError:
        return SourceProposal(entry_id=None, fallback=_fallback(question),
                              why="Source selection needs the model, which is unavailable right now.",
                              matched="none")
    entry = sources.entries.get(raw.entry_id or "")
    if entry is not None and entry.id in {"fx-frankfurter", "weather-open-meteo"} and re.search(r"\b(predict|prediction|forecast|tomorrow|next week|next month|next year|will be)\b", question, re.I):
        entry = None
    if entry is not None and entry.id == "football-pl-2015-16":
        years = {int(y) for y in YEAR.findall(question)}
        if not pinned_season(question) or years - {2015, 2016} or not re.search(r"\b(premier league|EPL|pass share)\b", question, re.I) or re.search(r"\b(world cup|champions league|IPL|la liga|bundesliga|serie a|ligue 1)\b", question, re.I):
            entry = None
    if entry is not None and entry.id == "wikipedia-pageviews" and re.search(r"\b(youtube|tiktok|instagram)\b", question, re.I) and not re.search(r"\b(wikipedia|wiki)\b", question, re.I):
        entry = None
    if entry is None:
        return SourceProposal(
            entry_id=None, fallback=_fallback(question, raw.fallback),
            why=(raw.why or "No catalogue entry matches this question.")[:300], matched="model")
    if entry.params is not None:
        try:
            validated = entry.params.model_validate(raw.params or {})
        except Exception:
            validated = None
        params = validated.model_dump(mode="json") if validated is not None else {}
    else:
        params = {}
    return SourceProposal(
        entry_id=entry.id, params=params,
        why=(raw.why or f"Chose {entry.name}.")[:300],
        fallback="none", matched="model",
    )
