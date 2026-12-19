"""FLOW steps 4-6: retrieve pages, read ANY content (sentences, lists, tables), verify every value.

The model decides WHERE to look and reads what was fetched. It never supplies a value from
memory: every value must be quoted from a fetched page, and Python checks the quote is on
that page and the value is inside the quote before anything is answered.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import quote as urlquote, unquote, urlsplit

from pydantic import Field

from contract import Model
from evidence.monid import public_url
from llm.client import ProviderError, structured

from .interpret import Interpretation
from .source import _patient

WIKI = "https://en.wikipedia.org/w/api.php?format=json&formatversion=2&"


class Where(Model):
    wikipedia: list[str] = Field(default_factory=list, max_length=4)
    urls: list[str] = Field(default_factory=list, max_length=3)
    searches: list[str] = Field(default_factory=list, max_length=3)


WHERE = ("You are a research librarian. Name WHERE the facts that answer this question are published, "
         "not the answer itself. wikipedia: up to 4 exact English Wikipedia article titles most likely to "
         "contain the needed values in their text, lists or tables (the topic's own article, a 'List of ...' "
         "article, a history or timeline article). urls: up to 3 exact public URLs of official or authoritative "
         "pages (publisher, statistics office, company newsroom/pricing page) only if you know them precisely. "
         "searches: up to 3 web searches an expert would type to find a page stating these values. "
         "Cover the asked time window.")


class Row(Model):
    item: str = ""
    date: str = ""
    value: str
    unit: str = ""
    quote: str
    page: int


class Read(Model):
    rows: list[Row] = Field(default_factory=list, max_length=40)


READ = ("Read the numbered passages and extract every value that answers the question (for every thing the question names, and every date in its time window), as rows: item (what "
        "the value is about), date (when it applied, as written or empty), value (exactly as written in the "
        "passage, e.g. '$10.99', '30.9', '1.2 million'), unit, quote (an exact, contiguous, copy of the words "
        "in the passage that state the value — copy character for character), page (the passage's page "
        "number). Copy item, date and unit as written in the quote or page title; leave date and unit empty when not explicit. "
        "For a simple comparison of total quantities, extract exactly one matching measure per named subject if available, not other quantities or per-period figures. A labelled fact on its own named article can use that page title as item. "
        "Only values literally present in the passages; never add, convert or estimate a value; never "
        "use outside knowledge. For a time window, also include the latest value set BEFORE the window if it still applied during it (and its date), so the answer can say it was unchanged. If the passages hold nothing relevant return no rows.")


SELF_CORRECT = re.compile(r"\\b(wait|actually|correction|i mean|scratch that)\\b|—\\s*no\\b", re.I)


class Say(Model):
    line: str


SAY = ("Write the plain one- or two-sentence answer to the question using ONLY the verified rows given; ignore rows that do not answer it. "
       "Compare the figures before writing; state the result once, never correct yourself mid-answer. "
       "If the question compares several things, give each one's figure. "
       "Lead with the figure(s). Copy each number exactly as it appears in the rows; write no other number "
       "except years and numbers from the question. If the rows show a change over time, say from what to "
       "what and when. If a requested year is missing, say plainly which years the figures cover. Never mention rows, passages, sources lists or how the data was gathered. No hedging, no markdown.")


# ---------------------------------------------------------------- retrieve

def _strip(text: str) -> str:
    text = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</(p|div|li|tr|h\d|table)>", "\n", text, flags=re.I)
    text = re.sub(r"</t[dh]>", " | ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = htmllib.unescape(text)
    text = re.sub(r"\[\s*(\d+|[a-z]|citation needed|note \d+)\s*\]", "", text, flags=re.I)
    return re.sub(r"[ \t\r\f\v]+", " ", text)


def _wiki_page(http, title: str) -> dict | None:
    try:
        return _wiki_page_raw(http, title)
    except Exception:  # a failed fetch is just a page we could not read
        return None


_WSEM = threading.BoundedSemaphore(3)   # at most three Wikipedia calls at once
_WCACHE: dict[str, tuple[float, object]] = {}


def _wiki_get(http, url: str):
    hit = _WCACHE.get(url)
    if hit and time.monotonic() - hit[0] < 6 * 3600:
        return 200, hit[1]
    status, body = 0, None
    for wait in (0.0, 1.5):
        if wait:
            time.sleep(wait)
        with _WSEM:
            status, body = http(url)
        if status != 429 and status < 500:
            break
    if status == 200 and body:
        if len(_WCACHE) >= 300:
            _WCACHE.pop(next(iter(_WCACHE)))
        _WCACHE[url] = (time.monotonic(), body)
    return status, body


def _wiki_page_raw(http, title: str) -> dict | None:
    """One call: the rendered article, prose and tables together."""
    status, parsed = _wiki_get(http, WIKI + "action=parse&prop=text&disableeditsection=1&disabletoc=1&redirects=1&page="
                               + urlquote(title))
    if status != 200 or not parsed or "parse" not in parsed:
        return None
    html = parsed["parse"].get("text") or ""
    if isinstance(html, dict):
        html = html.get("*", "")
    html = re.sub(r'<(?:div|ol|ul)[^>]*class="[^"]*(?:reflist|references|navbox|mw-references)[^"]*".*?</(?:div|ol|ul)>', " ",
                  html[:1_500_000], flags=re.S | re.I)
    text = _strip(html)
    if len(text) < 200:
        return None
    name = parsed["parse"].get("title") or title
    return {"url": "https://en.wikipedia.org/wiki/" + urlquote(name.replace(" ", "_")), "title": name,
            "text": text[:200000]}


def _wiki_search(http, query: str) -> list[str]:
    try:
        status, body = _wiki_get(http, WIKI + "action=query&list=search&srlimit=2&srsearch=" + urlquote(query))
    except Exception:
        return []
    return [h["title"] for h in (body or {}).get("query", {}).get("search", [])] if status == 200 else []


def _monid_pages(monid, urls: list[str]) -> list[dict]:
    out = []
    try:
        fetched = monid.fetch(urls[:3], prose=True)
    except Exception:  # a free fetch failing must not sink the others
        return out
    for d in fetched.get("documents", []):
        text = _strip(d.get("text") or "")
        url = d.get("final_url") or d["url"]
        if len(text) > 200 and public_url(url):
            out.append({"url": url, "title": str(d.get("title") or url)[:200],
                        "text": text[:150000], "receipts": [fetched["receipt"]] if fetched.get("receipt") else []})
    return out


def _pages(monid, urls: list[str]) -> list[dict]:
    """Untrusted URLs must never be fetched from the application host.

    Use the existing free-only Monid gateway; fixed-host Wikipedia requests
    remain available even when the Monid key is disabled.
    """
    urls = [u for u in dict.fromkeys(urls) if public_url(u)][:3]
    return _monid_pages(monid, urls) if monid is not None and urls else []


def retrieve(client, question: str, item: Interpretation, http, monid=None, deadline: float = 12.0) -> tuple[list[dict], list[str]]:
    payload = {"question": question, "reading": item.restatement, "measure": item.measure,
               "things": [e.name for e in item.entities], "time": item.time.chosen or item.time.asked}
    try:
        where = structured(client, Where, WHERE, payload, 500)
    except ProviderError:
        where = Where(searches=[item.restatement])
    tried = []
    docs: list[dict] = []
    # Prefer exact named subjects; a list article containing the name is not
    # a substitute for the subject's own source.
    names = [e.name.strip() for e in item.entities if e.named and e.name.strip()][:3]
    titles = list(dict.fromkeys(names + [t.strip() for t in where.wikipedia if t.strip()]))[:5]
    searches = where.searches[:1 if names and item.depth == "quick fact" and item.comparison == "versus" else 2]
    end = time.monotonic() + deadline
    pool = ThreadPoolExecutor(8)
    try:
        jobs = []
        for t in titles:
            jobs.append(pool.submit(_wiki_page, http, t))
        if monid is not None:
            # Wikipedia's direct API can be blocked or rate limited. Ask Monid
            # to fetch the same named public articles, not just unrelated tables.
            named_urls = ["https://en.wikipedia.org/wiki/" + urlquote(n.replace(" ", "_"), safe="") for n in names]
            if named_urls and item.depth == "quick fact" and item.comparison == "versus":
                jobs.append(pool.submit(_pages, monid, named_urls))
            urls = [u for u in where.urls if public_url(u) and u not in named_urls][:3]
            if urls:
                jobs.append(pool.submit(_pages, monid, urls))

            def searched(q):
                try:
                    res = monid.search(q, purpose="research")
                except Exception:
                    return []
                found = list(dict.fromkeys(s["url"] for s in res.get("sources", []) if s.get("url")))[:3]
                pages = _pages(monid, found) if found else []
                if res.get("receipt"):
                    for page in pages:
                        page.setdefault("receipts", []).append(res["receipt"])
                return pages
            for q in searches:
                jobs.append(pool.submit(searched, q))
        # Go with whatever has arrived by the deadline; slow sites are left behind, not waited for.
        done, _ = wait(jobs, timeout=max(0, end - time.monotonic()))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for j in jobs:
        if j not in done:
            continue
        try:
            got = j.result()
        except Exception:
            continue
        if isinstance(got, dict):
            docs.append(got)
        elif got:
            docs += got
    if not docs and time.monotonic() < end:
        # A fallback search must share the original retrieval budget, rather
        # than silently adding several synchronous network timeouts.
        def wiki_fallback():
            pages = []
            for title in _wiki_search(http, item.restatement)[:2]:
                if time.monotonic() >= end:
                    break
                page = _wiki_page(http, title)
                if page:
                    pages.append(page)
            return pages

        fallback_pool = ThreadPoolExecutor(1)
        try:
            job = fallback_pool.submit(wiki_fallback)
            done, _ = wait([job], timeout=max(0, end - time.monotonic()))
            if job in done:
                docs.extend(job.result())
        finally:
            fallback_pool.shutdown(wait=False, cancel_futures=True)
    tried = ([f"Wikipedia: {', '.join(titles)}"] if titles else []) + \
            ([f"Pages: {', '.join(where.urls)}"] if where.urls else []) + \
            ([f"Web search: {'; '.join(searches)}"] if where.searches else [])
    unique = {}
    for d in docs:
        existing = unique.get(d["url"])
        if existing is None or len(d["text"]) > len(existing["text"]):
            unique[d["url"]] = d
    return list(unique.values())[:9], tried


# ---------------------------------------------------------------- read

WORD = re.compile(r"[a-z0-9]+")
STOP = set("the a an of in on to for and or is are was were be by with what which who how many much does do "
           "did than more most less least over past last years year this that it its as at from".split())


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 1}


CURRENCY = re.compile(r"[$€£¥₹]|\b(usd|eur|gbp|per month|a month|/month|percent|%)\b", re.I)


def passages(docs: list[dict], question: str, item: Interpretation, limit_chars: int = 16000) -> list[dict]:
    measure = _words(item.measure or "") | _words(" ".join(w for w in question.split() if len(w) > 3))
    things = _words(" ".join(e.name for e in item.entities))
    scored = []
    for page, d in enumerate(docs):
        # Sentence groups of ~350 characters, so many distinct facts fit in the budget.
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])|\n+", d["text"])
        group = ""
        for sentence in sentences + [""]:
            if sentence and len(group) + len(sentence) < 350:
                group = (group + " " + sentence).strip()
                continue
            if len(group) >= 25 and re.search(r"\d", group):
                w = _words(group)
                score = 3 * len(measure & w) + 2 * len(things & w) + (2 if CURRENCY.search(group) else 0) \
                    + min(len(re.findall(r"\b(19|20)\d\d\b", group)), 3) * 0.5
                if score > 0:
                    scored.append((score, page, group))
            group = sentence.strip()
    # Best passages from every page in turn, so one long page cannot use the whole budget
    # (a comparison must read both subjects).
    by_page: dict[int, list] = {}
    for entry in sorted(scored, key=lambda s: -s[0]):
        by_page.setdefault(entry[1], []).append(entry)
    order = sorted(by_page, key=lambda p: -by_page[p][0][0])
    scored = [by_page[p][k] for k in range(max((len(v) for v in by_page.values()), default=0))
              for p in order if k < len(by_page[p])]
    out, used = [], 0
    for score, page, text in scored:
        if used + len(text) > limit_chars:
            continue
        out.append({"page": page, "text": text})
        used += len(text)
    return out


def _norm(text: str) -> str:
    text = text.replace(" ", " ").replace("\xa0", " ").replace("–", "-").replace("—", "-")
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def _digits(value: str) -> str:
    return re.sub(r"[^\d.]", "", value).strip(".")


def verify(rows: list[Row], docs: list[dict]) -> list[dict]:
    """Keep a row only if its quote is on the page it names and its value is inside the quote."""
    pages = [_norm(d["text"]) for d in docs]
    kept, seen = [], set()
    for r in rows:
        if not 0 <= r.page < len(docs):
            continue
        q = _norm(r.quote)
        digits = _digits(r.value)
        if len(q) < 4 or not digits or q not in pages[r.page]:
            continue
        # Do not concatenate digits across words, ignore signs, or accept
        # a substring (12 in 120, 5 in -5, 2 in 2.5).
        literal = _norm(r.value)
        if not re.search(r"(?<![\w.\-+])" + re.escape(literal) + r"(?![\w]|[.,]\d)", q):
            continue
        context = q + " " + _norm(docs[r.page]["title"])
        # Labels must themselves be grounded in the quoted context; a value in
        # one paragraph does not establish a date or entity invented beside it.
        own = r.item.strip() and _own_article(r.item, docs[r.page]["title"], docs[r.page]["url"])
        grounded = lambda field: not field.strip() or re.search(r"(?<!\w)" + re.escape(_norm(field)) + r"(?!\w)", context)
        # A unit label is display only: one not written in the quote ("m" for "metres") is dropped, not the value.
        if not grounded(r.unit):
            r = r.model_copy(update={"unit": ""})
        # Every word of the item label must be in the quote or page title (any order): "Lake Superior
        # maximum depth" on the Lake Superior page saying "a maximum depth of" is grounded; an invented
        # name is not.
        words_here = set(re.findall(r"\w+", context))
        item_ok = grounded(r.item) or own or set(re.findall(r"\w+", _norm(r.item))) <= words_here
        if not item_ok or not grounded(r.date):
            continue
        key = (r.item.lower(), r.date, literal)
        if key in seen:
            continue
        seen.add(key)
        kept.append({"item": r.item, "date": r.date, "value": r.value, "unit": r.unit, "quote": r.quote.strip(),
                     "url": docs[r.page]["url"], "title": docs[r.page]["title"]})
    return kept


def read(client, question: str, item: Interpretation, docs: list[dict]) -> list[dict]:
    texts = passages(docs, question, item)
    if not texts:
        return []
    payload = {"question": question, "reading": item.restatement, "time": item.time.chosen or "",
               "passages": [{"page": p["page"], "title": docs[p["page"]]["title"], "text": p["text"]} for p in texts]}
    try:
        got = structured(client, Read, READ, payload, 1800)
    except ProviderError:
        return []
    return verify(got.rows, docs)


# ---------------------------------------------------------------- answer

def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def _fallback(rows: list[dict]) -> str:
    dated = [r for r in rows if re.search(r"\d{4}", r["date"])]
    if len(dated) >= 2:
        dated.sort(key=lambda r: re.findall(r"\d{4}", r["date"])[0])
        return "; ".join(f"{r['date']}: {r['value']}" for r in dated[:8]) + f" ({dated[0]['item']})."
    return "; ".join(f"{r['item']}: {r['value']}" + (f" ({r['date']})" if r["date"] else "") for r in rows[:4]) + "."


# A named article's explicit count field is a general structured fact, not a
# provider-specific adapter. Never reinterpret arbitrary prose as a field.
_COUNT_WORDS = {"number", "no", "count", "total", "of", "the"}
_FIELD = re.compile(r"^\s*\|?\s*([^|:\n]+?)\s*(?:\||:)\s*([0-9]+(?:,[0-9]{3})*)\s*\|?\s*$")


def _count_terms(text):
    # A model may append a redundant subject label, e.g. "number of
    # employees of the company". Only strip an explicit generic subject
    # suffix; retain all measurement qualifiers such as regular, active,
    # annual, former, and paid.
    text = re.sub(r"\s+of\s+(?:the|each)\s+(?:tv series|television series|series|shows?|compan(?:y|ies)|organizations?|countries|country|cities|city|teams?)\s*$", "", text, flags=re.I)
    return {w.rstrip("s") for w in WORD.findall(text.lower()) if w not in _COUNT_WORDS}


def _named_article(entity, title, url):
    parsed = urlsplit(url)
    article_title = unquote(parsed.path.removeprefix("/wiki/")).replace("_", " ")
    cleaned_title = re.sub(r"\s*[-–]\s*Wikipedia$", "", title, flags=re.I)
    def name(value):
        return " ".join(re.findall(r"\w+", value.casefold()))
    return (parsed.scheme == "https" and parsed.hostname == "en.wikipedia.org"
            and parsed.path.startswith("/wiki/") and name(entity) == name(article_title)
            and name(entity) == name(cleaned_title))


def _labelled_count(item, quote):
    # Only counts without explicit time/units/filters are eligible. Do not
    # compare rates, dated populations, prices, or inferred equivalent units.
    if (item.depth != "quick fact" or item.time.asked or item.time.start or (item.time.end and not item.time.default_used)):
        return None
    match = _FIELD.fullmatch(quote)
    if (not match or len(match[2].replace(",", "")) > 16 or re.search(r"\d", match[1])
            or not re.search(r"\b(?:number|no|count)\b", match[1] + " " + item.measure, re.I)):
        return None
    if not _count_terms(match[1]) or _count_terms(match[1]) != _count_terms(item.measure):
        return None
    return match[2]


def _count_entities(item, question):
    from . import quick
    if not item or item.comparison != "versus" or item.issues:
        return []
    entities = quick._comparison_entities(item, question)
    if len(entities) != 2 or len([e for e in item.entities if e.named]) != 2:
        return []
    # Avoid interpreting a scoped count as an all-time article field. Only
    # allow straightforward comparisons after the explicit entity names.
    rest = " " + " ".join(WORD.findall(question.lower())) + " "
    for e in sorted(entities, key=lambda e: len(e.name), reverse=True):
        token = " " + " ".join(WORD.findall(e.name.lower())) + " "
        if token not in rest:
            return []
        rest = rest.replace(token, " ", 1)
    allowed = set("which what who how many number count total regular aired has have had did does do is are were was of the a an and or vs versus compare comparison between more fewer most least greater less than much both each for in".split()) | set(WORD.findall(item.measure.lower()))
    # Generic work/entity words may appear in a direct comparison.
    allowed |= {"tv", "television", "series", "show", "shows", "film", "films", "company", "companies", "country", "countries", "city", "cities", "team", "teams"}
    if set(rest.split()) - allowed:
        return []
    return entities


def literal_count_rows(item, question, docs):
    entities = _count_entities(item, question)
    if not entities:
        return []
    rows = []
    for entity in entities:
        hits = []
        for i, doc in enumerate(docs):
            if not _named_article(entity.name, doc["title"], doc["url"]):
                continue
            for line in doc["text"].splitlines():
                literal = _labelled_count(item, line.strip())
                if literal:
                    hits.append(Row(item=entity.name, value=literal, quote=line.strip(), page=i))
        if not hits or len({h.value.replace(",", "") for h in hits}) != 1:
            return []
        rows.append(hits[0])
    verified = verify(rows, docs)
    return verified if len(verified) == len(entities) else []


def _own_article(entity, title, url):
    """The subject's own Wikipedia article, also when the article drops a generic word
    ("Yangtze" for "Yangtze River")."""
    if _named_article(entity, title, url):
        return True
    parsed = urlsplit(url)
    if parsed.hostname != "en.wikipedia.org" or not parsed.path.startswith("/wiki/"):
        return False
    words = lambda v: set(re.findall(r"\w+", v.casefold()))
    page = words(unquote(parsed.path.removeprefix("/wiki/")).replace("_", " "))
    shown = words(re.sub(r"\s*[-–]\s*Wikipedia$", "", title, flags=re.I))
    return bool(page) and page == shown and page <= words(entity) and len(page) >= max(1, len(words(entity)) - 1)


def _comparison_rows(item: Interpretation, question: str, rows: list[dict]) -> list[dict]:
    """Every named subject needs at least one value grounded to it: its quote names only that
    subject, or the quote sits on the subject's own article and names no other subject.
    Several grounded values for one subject (km and miles, main stem and system) are kept."""
    from . import quick
    entities = quick._comparison_entities(item, question)
    if len(entities) < 2 or any(not quick._words(e.name) for e in entities):
        return []
    found = []
    for entity in entities:
        grounded = []
        for r in rows:
            words = " " + " ".join(quick._words(r["quote"])) + " "
            mentions = [e for e in entities if " " + " ".join(quick._words(e.name)) + " " in words]
            own_page = _own_article(entity.name, r["title"], r["url"])
            labelled = set(quick._words(entity.name)) <= set(quick._words(r["item"]))   # "Mont Blanc elevation" names Mont Blanc
            if mentions == [entity] or (not mentions and own_page and labelled):
                grounded.append(r)
            elif not mentions and own_page and _labelled_count(item, r["quote"]) == r["value"]:
                grounded.append(r)
        if not grounded:
            return []
        # The subject's own page first, then by order read; at most three values per subject.
        grounded.sort(key=lambda r: not _own_article(entity.name, r["title"], r["url"]))
        for r in grounded[:3]:
            if r not in found:
                found.append(r)
    return found


def answer(client, question: str, item: Interpretation, http, monid=None, *, prefetched=None) -> dict | None:
    # A complete comparison grounded in documents already fetched for this
    # exact question does not need another search/fetch cycle. Incomplete
    # comparisons still take the normal research path.
    if prefetched and item and item.comparison == "versus":
        docs = prefetched.get("documents", [])
        if docs:
            result = answer_from_documents(client, question, item, docs, ["Previously fetched source documents"])
            if result and result["status"] == "answered":
                for receipt in prefetched.get("receipts", []):
                    if receipt not in result["receipts"]:
                        result["receipts"].append(receipt)
                return result
    docs, tried = retrieve(client, question, item, http, monid)
    return answer_from_documents(client, question, item, docs, tried)


def answer_from_documents(client, question, item, docs, tried) -> dict | None:
    if not docs:
        return None
    direct = literal_count_rows(item, question, docs)
    rows = direct or read(client, question, item, docs)
    if not rows:
        return {"status": "missing", "tried": tried, "pages": [d["title"] for d in docs]}
    if item and item.comparison == "versus":
        rows = _comparison_rows(item, question, rows)
        if not rows:
            return {"status": "missing", "tried": tried, "pages": [d["title"] for d in docs]}
        # Keep source qualifiers and scope; do not reduce a quote to a relabelled value.
        line = " ".join((r["item"] + ": " if _labelled_count(item, r["quote"]) == r["value"] and _named_article(r["item"], r["title"], r["url"]) else "")
                        + "“" + r["quote"] + "”" for r in rows)
        if not direct:
            # A plain answer from the grounded rows only; every number must come from them.
            allowed = set().union(*(_numbers(r["value"] + " " + r["quote"] + " " + r["date"]) for r in rows)) | _numbers(question)
            try:
                said = structured(client, Say, SAY, {"question": question, "rows": [
                    {k: r[k] for k in ("item", "date", "value", "unit", "quote")} for r in rows]}, 400).line.strip()
                if said and _numbers(said) <= allowed and not SELF_CORRECT.search(said):
                    line = said
            except Exception:  # the quoted line stands when no checked sentence is available
                pass
        if direct and len(rows) == 2:
            a, b = sorted(rows, key=lambda r: int(r["value"].replace(",", "")), reverse=True)
            gap = int(a["value"].replace(",", "")) - int(b["value"].replace(",", ""))
            line = "; ".join(f"{r['item']}: {r['value']}" for r in rows) + "."
            line += f" {a['item']} has {gap:,} more in these published counts." if gap else " The published counts are equal."
    else:
        allowed = set().union(*(_numbers(r["value"] + " " + r["quote"] + " " + r["date"]) for r in rows)) | _numbers(question)
        line = None
        try:
            said = structured(client, Say, SAY, {"question": question, "rows": [
                {k: r[k] for k in ("item", "date", "value", "unit", "quote")} for r in rows]}, 400).line.strip()
            if said and _numbers(said) <= allowed and not SELF_CORRECT.search(said):
                line = said
        except ProviderError:
            pass
        line = line or _fallback(rows)
    first = rows[0]
    if item and item.comparison == "versus":
        table_columns = ["quote", "source"]
        table_rows = [[r["quote"], r["title"]] for r in rows[:12]]
    else:
        table_columns = ["item", "date", "value", "unit", "source"]
        table_rows = [[r["item"], r["date"], r["value"], r["unit"], r["title"]] for r in rows[:12]]
    receipts = []
    for doc in docs:
        for receipt in doc.get("receipts", []):
            if receipt not in receipts:
                receipts.append(receipt)
    return {"status": "answered", "line": line, "kind": "read", "receipts": receipts,
            "evidence": "“" + first["quote"][:300] + "”",
            "quotes": [{"quote": r["quote"][:300], "url": r["url"], "title": r["title"]} for r in rows[:8]],
            "source": {"name": first["title"], "url": first["url"]},
            "offers": [], "caveats": [f"Read from {len({r['url'] for r in rows})} page(s); extracted values were checked against source text; check the scope and context."],
            "table": {"columns": table_columns, "rows": table_rows},
            "rows": rows, "tried": tried, "next": None}
