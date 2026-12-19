"""Narrow, deterministic reference lookups before open-ended web research.

TVmaze's public API publishes complete regular episode lists (specials excluded).
No model supplies counts or chooses among ambiguous fuzzy search results.
"""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date
import re
import unicodedata
from urllib.parse import quote

from sources import SourceFetchError
from .interpret import blocking

BASE = "https://api.tvmaze.com"


def _name(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def _eligible(question, item, today):
    if (blocking(item) or item.category != "film-tv" or item.depth != "quick fact"
            or item.comparison not in ("lookup", "versus") or item.time.asked
            or item.time.start or item.issues
            or (item.time.end is not None and
                (not item.time.default_used or item.time.end != today))):
        return []
    # A default as-of-today end date is not an explicit historical filter.
    # Interpretations are natural language: harmless articles and subject
    # labels must not disqualify an otherwise exact count request. Require
    # an episode term and reject qualifiers that change what is counted.
    measure_words = set(_name(item.measure).split())
    if (not measure_words & {"episode", "episodes"} or
            measure_words - {"total", "number", "count", "of", "the", "each", "both", "their", "respective", "aired",
                             "regular", "tv", "television", "series", "show", "shows",
                             "episode", "episodes"}):
        return []
    entities = [e for e in item.entities if e.named]
    n = 2 if item.comparison == "versus" else 1
    if len(entities) != n or any(e.kind != "work" or e.status == "nonexistent" for e in entities):
        return []
    names = [e.name for e in entities]
    # Remove the title words before checking modifiers: a show may itself have
    # a year, number or the word "season" in its name.
    rest = " " + _name(question) + " "
    for name in sorted(names, key=len, reverse=True):
        token = " " + _name(name) + " "
        if token not in rest:
            return []
        rest = rest.replace(token, " ", 1)
    allowed = set("which what who how many number count total regular aired episode episodes tv television show shows series has have had did does do is are were was of the a an and or vs versus compare comparison between more fewer most least greater less than much both each for in".split())
    if not re.search(r"\bepisodes?\b", rest) or set(rest.split()) - allowed:
        return []
    return names if len({_name(n) for n in names}) == len(names) else []


def _count(http, title, today):
    status, results = http(f"{BASE}/search/shows?q={quote(title, safe='')}")
    if status != 200 or not isinstance(results, list):
        return None
    matches = [r["show"] for r in results if isinstance(r, dict) and isinstance(r.get("show"), dict)
               and isinstance(r["show"].get("name"), str) and _name(r["show"]["name"]) == _name(title)]
    if len(matches) != 1:
        return None
    show = matches[0]
    sid = show.get("id")
    if type(sid) is not int or sid <= 0 or show.get("status") != "Ended":
        return None
    url = f"{BASE}/shows/{sid}/episodes"
    status, episodes = http(url)
    if status != 200 or not isinstance(episodes, list) or not 1 <= len(episodes) <= 5000:
        return None
    ids, positions = set(), set()
    for ep in episodes:
        if not isinstance(ep, dict):
            return None
        eid, season, number = ep.get("id"), ep.get("season"), ep.get("number")
        if any(type(x) is not int or x <= 0 for x in (eid, season, number)) or eid in ids or (season, number) in positions:
            return None
        if ep.get("type") != "regular":
            return None
        try:
            aired = date.fromisoformat(ep.get("airdate") or "")
        except (TypeError, ValueError):
            return None
        if aired >= today:
            return None
        ids.add(eid)
        positions.add((season, number))
    return show["name"], len(ids), url, sid


def episode_answer(question, item, http, today, *, trace=None):
    trace = trace if trace is not None else []
    names = _eligible(question, item, today)
    if not names:
        return None
    trace.append("TVmaze: exact completed-series count lookup attempted")
    pool = ThreadPoolExecutor(max_workers=len(names))
    try:
        jobs = [pool.submit(_count, http, name, today) for name in names]
        done, pending = wait(jobs, timeout=10)
        if pending:
            trace.append("TVmaze: retrieval deadline reached")
            return None
        rows = [job.result() for job in jobs]
    except (SourceFetchError, OSError, ValueError, TypeError, LookupError) as exc:
        trace.append(f"TVmaze: upstream lookup failed ({type(exc).__name__})")
        return None
    finally:
        # A slow provider must not delay the ordinary research fallback.
        pool.shutdown(wait=False, cancel_futures=True)
    missing = [name for name, row in zip(names, rows) if row is None]
    if missing:
        trace.append("TVmaze: no exact complete episode list for " + ", ".join(missing))
        return None
    if len({r[3] for r in rows}) != len(rows):
        trace.append("TVmaze: titles resolved to the same record")
        return None
    trace.append("TVmaze: matched and counted all named series")
    first = rows[0]
    if len(rows) == 1:
        line = f"{first[0]} has {first[1]} regular episodes."
    else:
        second = rows[1]
        line = f"{first[0]}: {first[1]} regular episodes; {second[0]}: {second[1]}."
        gap = abs(first[1] - second[1])
        if gap:
            larger, smaller = (first, second) if first[1] > second[1] else (second, first)
            line += f" {larger[0]} has {gap} more than {smaller[0]}."
        else:
            line += " They have the same number."
    return {"status": "answered", "kind": "versus" if len(rows) == 2 else "lookup", "line": line,
            "source": {"name": f"TVmaze · {first[0]} episodes", "url": first[2]},
            "references": [{"name": f"TVmaze · {name} episodes", "url": url} for name, _, url, _ in rows[1:]],
            "table": {"columns": ["TV series", "Regular episodes"], "rows": [[r[0], r[1]] for r in rows]},
            "caveats": ["Counts are calculated from TVmaze's regular episode records for completed series. Specials are excluded.",
                        "Source: TVmaze, CC BY-SA; records can be corrected by the publisher."],
            "offers": [], "next": None}
