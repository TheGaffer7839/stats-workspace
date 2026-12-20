"""FLOW steps 4-6: retrieve pages, read ANY content (sentences, lists, tables), verify every value.

The model decides WHERE to look and reads what was fetched. It never supplies a value from
memory: every value must be quoted from a fetched page, and Python checks the quote is on
that page and the value is inside the quote before anything is answered.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed, TracedPool as ThreadPoolExecutor
import html as htmllib
import json
import logging
import re
import threading
import time
from concurrent.futures import wait
from urllib.parse import quote as urlquote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import Field

from contract import Model
from .facts import describe as describe_fact, facts as facts_of, identity
from .grounding import canonical_unit, measure_matches, numeric_value, period_matches, stated_units, value_context, adjacent_units
from .tables import number_of, series_tables, tables as html_tables, year_of
from evidence.monid import public_url
from llm.client import ProviderError, structured

from . import findings
from .interpret import Interpretation
from .source import _patient

WIKI = "https://en.wikipedia.org/w/api.php?format=json&formatversion=2&"


class Where(Model):
    wikipedia: list[str] = Field(default_factory=list, max_length=4)
    urls: list[str] = Field(default_factory=list, max_length=3)
    searches: list[str] = Field(default_factory=list, max_length=3)


WHERE = ("You are a research librarian. Name WHERE each of the facts_needed is published, "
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
        "Set item to just the name of the thing the value is about, as written in facts_needed or the page title (a name only, no measure or unit). "
        "For a simple comparison of total quantities, extract exactly one matching measure per named subject if available, not other quantities or per-period figures. A labelled fact on its own named article can use that page title as item. "
        "Only values literally present in the passages; never add, convert or estimate a value; never "
        "use outside knowledge. For a time window, also include the latest value set BEFORE the window if it still applied during it (and its date), so the answer can say it was unchanged. If the passages hold nothing relevant return no rows.")


SELF_CORRECT = re.compile(r"\\b(wait|actually|correction|i mean|scratch that)\\b|—\\s*no\\b", re.I)


class Say(Model):
    line: str


SAY = ("Write the plain one- or two-sentence answer to the question using ONLY the verified rows given; ignore rows that do not answer it. "
       "Do not mention the facts listed under missing; they are reported separately. "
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
    text = re.sub(r"\{\{[^{}]*\}\}", " ", text)                       # wiki templates
    text = re.sub(r'"[\w-]+"\s*:\s*\{\s*"wt"\s*:\s*"[^"]*"\s*\}', " ", text)  # Parsoid template JSON
    return re.sub(r"[ \t\r\f\v]+", " ", text)


def _wiki_page(http, title: str) -> dict | None:
    try:
        page = _wiki_page_raw(http, title)
    except Exception:   # a failed fetch is just a page we could not read
        page = None
    if page:
        return page
    # The API refused (throttled) or failed: read the plain article page instead, tables included.
    _space()
    page = _direct("https://en.wikipedia.org/wiki/" + urlquote(title.replace(" ", "_"), safe=""))
    if page:
        return page
    # No article by that exact name (a guessed title): use the closest real article Wikipedia's search finds.
    try:
        found = [t for t in _wiki_search(http, title)[:1] if t.casefold() != title.casefold()]
    except Exception:
        found = []
    for t in found:
        try:
            page = _wiki_page_raw(http, t)
        except Exception:
            page = None
        if page:
            return page
    return None


_WSEM = threading.BoundedSemaphore(3)   # at most three Wikipedia calls at once
_WCACHE: dict[str, tuple[float, object]] = {}
_WLAST = [0.0]
_WLOCK = threading.Lock()


def _space(gap: float = 0.25) -> None:
    """Keep Wikipedia calls at least `gap` seconds apart, so a busy server is not throttled."""
    with _WLOCK:
        delay = _WLAST[0] + gap - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _WLAST[0] = time.monotonic()


def _wiki_get(http, url: str):
    hit = _WCACHE.get(url)
    if hit and time.monotonic() - hit[0] < 6 * 3600:
        return 200, hit[1]
    status, body = 0, None
    for wait in (0.0, 1.5, 4.0):
        if wait:
            time.sleep(wait)
        with _WSEM:
            _space()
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
    found_tables = html_tables(html)
    text = _strip(html)
    if len(text) < 200:
        return None
    name = parsed["parse"].get("title") or title
    return {"url": "https://en.wikipedia.org/wiki/" + urlquote(name.replace(" ", "_")), "title": name,
            "text": text[:200000], "tables": found_tables}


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


# Hosts the app may fetch itself: official, statistics, reference and established news sites.
# Anything else goes through Monid's gateway, never from the application host.
TRUSTED_HOSTS = {
    "wikipedia.org", "stlouisfed.org", "bls.gov", "census.gov", "britannica.com", "worldbank.org", "imf.org", "oecd.org", "un.org", "who.int",
    "ourworldindata.org", "eurostat.ec.europa.eu", "europa.eu", "destatis.de", "insee.fr", "istat.it",
    "ine.es", "cbs.nl", "scb.se", "ssb.no", "stat.fi", "dst.dk", "statistik.at", "bfs.admin.ch",
    "reuters.com", "apnews.com", "bbc.co.uk", "bbc.com", "theguardian.com", "nytimes.com", "ft.com",
    "bloomberg.com", "cnbc.com", "economist.com", "npr.org", "aljazeera.com", "theverge.com",
    "techcrunch.com", "wsj.com", "washingtonpost.com", "cnn.com", "forbes.com", "nature.com",
    "sciencedirect.com", "nasa.gov", "noaa.gov", "esa.int", "fifa.com", "uefa.com", "olympics.com",
    "nba.com", "premierleague.com", "imdb.com", "boxofficemojo.com", "the-numbers.com",
}
TRUSTED_SUFFIX = re.compile(r"\.(gov|mil|edu|int)$|\.(gov|gob|go|govt|gouv|ac|edu)\.[a-z]{2}$|\.gc\.ca$|\.europa\.eu$")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def trusted(url: str) -> bool:
    if not public_url(url) or urlsplit(url).scheme != "https":
        return False
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return bool(TRUSTED_SUFFIX.search(host)) or any(host == h or host.endswith("." + h) for h in TRUSTED_HOSTS)


class _TrustedRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted(newurl):
            return None          # never follow a trusted page to an untrusted or private host
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = build_opener(_TrustedRedirects)


def _direct(url: str) -> dict | None:
    """Fetch an allow-listed public page from the app host. None on any failure."""
    if not trusted(url):
        return None
    try:
        with _OPENER.open(Request(url, headers={"User-Agent": UA, "Accept-Language": "en"}), timeout=6) as r:
            if r.status != 200 or "html" not in (r.headers.get("Content-Type") or "html"):
                return None
            raw = r.read(1_500_000).decode(r.headers.get_content_charset() or "utf-8", "ignore")
            final = r.geturl()
    except Exception:
        return None
    if not trusted(final):
        return None
    title = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.S | re.I)
    text = _strip(raw)
    if len(text) < 300:
        return None
    return {"url": final, "title": htmllib.unescape(title.group(1).strip())[:200] if title else final,
            "text": text[:150000], "tables": html_tables(raw)}


def _pages(monid, urls: list[str]) -> list[dict]:
    """Allow-listed hosts are fetched directly; every other URL only through Monid's free gateway."""
    urls = [u for u in dict.fromkeys(urls) if public_url(u)][:4]
    mine = [u for u in urls if trusted(u)]
    docs = []
    if mine:
        with ThreadPoolExecutor(len(mine)) as pool:
            got = list(pool.map(_direct, mine))
        docs = [d for d in got if d]
        urls = [u for u, d in zip(mine, got) if not d] + [u for u in urls if u not in mine]
    if urls and monid is not None:
        docs += _monid_pages(monid, urls[:3])
    return docs


def retrieve(client, question: str, item: Interpretation, http, monid=None, deadline: float = 12.0) -> tuple[list[dict], list[str]]:
    needed = facts_of(item)
    payload = {"question": question, "reading": item.restatement, "measure": item.measure,
               "things": [e.name for e in item.entities], "time": item.time.chosen or item.time.asked,
               "facts_needed": [describe_fact(f) + (f" · {f['period']}" if f["period"] else "") for f in needed]}
    try:
        where = structured(client, Where, WHERE, payload, 500)
    except ProviderError:
        where = Where(searches=[item.restatement])
    tried = []
    docs: list[dict] = []
    # Prefer exact named subjects; a list article containing the name is not
    # a substitute for the subject's own source.
    names = [e.name.strip() for e in item.entities if e.named and e.name.strip()]
    names = list(dict.fromkeys(names + [f["thing"] for f in needed if f["thing"]]))[:4]
    titles = list(dict.fromkeys(names + [t.strip() for t in where.wikipedia if t.strip()]))[:5]
    searches = where.searches[:1 if names and item.depth == "quick fact" and item.comparison == "versus" else 2]
    end = time.monotonic() + deadline
    pool = ThreadPoolExecutor(8)
    try:
        jobs = []
        for t in titles:
            jobs.append(pool.submit(_wiki_page, http, t))
        if monid is None:
            urls = [u for u in where.urls if trusted(u)][:3]
            if urls:
                jobs.append(pool.submit(_pages, None, urls))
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
                    # Search is down: the same query on Wikipedia keeps the answer reachable.
                    return [p for p in (_wiki_page(http, t) for t in _wiki_search(http, q)[:1]) if p]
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
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])|\n+", unescape_numbers(d["text"]))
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
    text = unescape_numbers(text).replace(" ", " ").replace("\xa0", " ").replace("–", "-").replace("—", "-")
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def _digits(value: str) -> str:
    return re.sub(r"[^\d.]", "", value).strip(".")


def verify(rows: list[Row], docs: list[dict], things: list[str] | None = None) -> list[dict]:
    """Keep a row only if its quote is on the page it names and its value is inside the quote."""
    pages = [_norm(d["text"]) for d in docs]
    kept, seen = [], set()
    for r in rows:
        if not 0 <= r.page < len(docs):
            continue
        r = r.model_copy(update={"value": unescape_numbers(r.value), "quote": unescape_numbers(r.quote)})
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
        label = set(re.findall(r"\w+", _norm(r.item)))
        # The subject named in the label must be on the page; measure words in a label only describe.
        named_here = any(t and set(re.findall(r"\w+", _norm(t))) <= label and set(re.findall(r"\w+", _norm(t))) <= words_here
                         for t in (things or []))
        item_ok = grounded(r.item) or own or label <= words_here or named_here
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
               "facts_needed": facts_of(item),
               "passages": [{"page": p["page"], "title": docs[p["page"]]["title"], "text": p["text"]} for p in texts]}
    try:
        got = structured(client, Read, READ, payload, 1800)
    except ProviderError:
        return []
    return verify(got.rows, docs, [f["thing"] for f in facts_of(item) if f["thing"]])


# ---------------------------------------------------------------- answer

def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", unescape_numbers(text))}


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
    match = _FIELD.fullmatch(unescape_numbers(quote))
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


def _grounded(thing: str, things: list[str], rows: list[dict]) -> list[dict]:
    """Rows that belong to this thing: the quote names only this thing among those asked about, or the row
    is labelled with it and sits on its own article (or on no other asked thing's article)."""
    from . import quick
    out = []
    for r in rows:
        words = " " + " ".join(quick._words(r["quote"])) + " "
        mentions = [t for t in things if " " + " ".join(quick._words(t)) + " " in words]
        label = set(quick._words(r["item"]))
        named = [t for t in things if set(quick._words(t)) and set(quick._words(t)) <= label]
        others_page = any(_own_article(o, r["title"], r["url"]) for o in things if o != thing)
        if named and thing not in named:
            continue          # labelled as another asked thing: never counted for this one
        labelled = thing in named
        if mentions == [thing] or (not mentions and labelled and not others_page and
                                     (_own_article(thing, r["title"], r["url"]) or
                                      " " + " ".join(quick._words(thing)) + " " in
                                      " " + " ".join(quick._words(r["title"])) + " ")):
            out.append(r)
    out.sort(key=lambda r: not _own_article(thing, r["title"], r["url"]))
    return out


def by_fact(item, rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Bind observations to the requested thing, measure, period and unit."""
    needed = facts_of(item)
    if not needed:
        return [], [], rows
    things = list(dict.fromkeys(f["thing"] for f in needed if f["thing"]))
    found, missing, kept = [], [], []
    for f in needed:
        candidates = _grounded(f["thing"], things, rows) if f["thing"] else rows
        mine = []
        for r in rows:
            if r.get("from_table"):
                if tuple(r.get("fact_identity", ())) != identity(f):
                    continue
            elif r not in candidates or not measure_matches(f["measure"], value_context(r["quote"], r["value"]), f["thing"]):
                continue
            if not (item.time.default_used and re.search(r"\bas of\b", f["period"], re.I)) and not period_matches(f["period"], r.get("date", ""), r["quote"]):
                continue
            unit = canonical_unit(r.get("unit", ""))
            requested = canonical_unit(f["unit"])
            if requested and requested != unit:
                if unit:
                    continue
                literal = re.escape(r["value"].strip())
                # An omitted label can be recovered from a literal number-unit pair.
                adjacent = re.search(literal + r"\s+" + re.escape(f["unit"]) + r"(?!\w)", r["quote"], re.I)
                if not adjacent and requested not in stated_units(r["value"]):
                    continue
                unit = requested
                r = {**r, "unit": requested}
            adjacent = adjacent_units(r["quote"], r["value"])
            if unit and adjacent and unit not in adjacent:
                continue
            # A unit attached to another number in this quote cannot label
            # a bare numeric observation. A table header is separate evidence.
            if (unit and not r.get("from_table") and not adjacent and not stated_units(r["value"])
                    and unit in stated_units(r["quote"])):
                continue
            if unit and numeric_value(r["value"], unit) is None:
                continue
            # A year label is never the observation for a non-date measurement.
            if re.fullmatch(r"(?:19|20)\d{2}", r["value"].strip()) and (r["value"] in r.get("date", "") or re.search(r"\b(?:in|since|during|launched|founded|opened)\s+" + r["value"] + r"\b", r["quote"], re.I)) and not re.search(r"\b(year|date)\b", f["measure"], re.I):
                continue
            mine.append({**r, "fact_measure": f["measure"], "fact_period": f["period"]})
        (found if mine else missing).append(f)
        kept += [r for r in mine if r not in kept]
    return found, missing, kept


def not_found_line(missing: list[dict], docs: list[dict], partial: bool) -> str:
    what = "; ".join(describe_fact(f) + (f" ({f['period']})" if f.get("period") and f["period"] != "latest available" else "") for f in missing) or "the value asked about"
    read_from = ", ".join(list(dict.fromkeys(str(d.get("title") or d["url"])[:60] for d in docs))[:4])
    if partial:
        return f"Not found: {what}" + (f" (read {read_from})." if read_from else ".")
    return f"I couldn’t find {what}" + (f" in the pages I read: {read_from}." if read_from else ": no page could be read.")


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


class Group(Model):
    thing: str = ""          # the missing fact's thing, copied exactly
    group: str = ""
    members: list[str] = Field(default_factory=list, max_length=30)


class Second(Model):
    wikipedia: list[str] = Field(default_factory=list, max_length=4)
    searches: list[str] = Field(default_factory=list, max_length=3)
    groups: list[Group] = Field(default_factory=list, max_length=3)


SECOND = ("A first search did not find these facts. Name up to 4 exact English Wikipedia article titles whose TABLES "
          "hold them: ranking tables ('List of countries by ...', 'Average human height by country'), price or value "
          "by year tables ('History of ...', '... by year'), statistics articles ('Inflation in the United States'). "
          "Prefer one article whose table covers several of the facts. searches: up to 3 web searches that would find "
          "any page (statistics office, data site, news, report) with a TABLE of these numbers, e.g. '<measure> by "
          "year', '<measure> by country table'. If a thing is a group (a region, union or bloc "
          "such as 'the EU', 'the Nordic countries', 'G7', 'Europe'), put it in groups: thing = that fact's thing "
          "copied exactly, group = its usual name, members = its member names, so the figure can be computed.")


class RowPick(Model):
    doc: int = -1
    table: int = -1
    label_column: str = ""
    value_column: str = ""
    unit: str = ""


ROWPICK = ("These tables come from pages already fetched. Pick the ONE table and two columns that give the fact's "
           "measure for the listed names: label_column holds the names, value_column holds exactly that measure "
           "(not a rank, change or a different measure). Copy column names exactly. unit only if the column or "
           "caption states it. If no table has it, return doc -1.")


def _name_in(name: str, cell: str) -> bool:
    a = " ".join(WORD.findall((name or "").casefold()))
    return bool(a) and f" {a} " in " " + " ".join(WORD.findall((cell or "").casefold())) + " "


def entity_rows(client, fact: dict, names: list[str], docs: list[dict], group: str | None = None) -> list[dict]:
    """Make our own table: values for each name from a ranking table on the fetched pages. For a group,
    the members' values and their unweighted mean, computed in Python and labelled as such."""
    cand = []
    for i, d in enumerate(docs):
        for j, t in enumerate(d.get("tables") or []):
            cols = list(zip(*t["rows"])) if t["rows"] else []
            hits = max((sum(any(_name_in(n, c) for c in col) for n in names) for col in cols), default=0)
            if hits >= max(1, (len(names) + 1) // 2):
                cand.append((hits, i, j, t))
    if not cand:
        return []
    cand.sort(key=lambda x: -x[0])
    shown = [{"doc": i, "table": j, "page": docs[i]["title"], "caption": t["caption"], "columns": t["columns"],
              "first_rows": t["rows"][:3]} for _, i, j, t in cand[:8]]
    try:
        pick = structured(client, RowPick, ROWPICK, {"fact": describe_fact(fact), "names": names[:30], "tables": shown}, 300)
    except Exception:
        return []
    match = [(i, j, t) for _, i, j, t in cand if i == pick.doc and j == pick.table]
    if not match or pick.label_column not in match[0][2]["columns"] or pick.value_column not in match[0][2]["columns"]:
        return []
    i, j, t = match[0]
    li, vi = t["columns"].index(pick.label_column), t["columns"].index(pick.value_column)
    header = pick.value_column
    if li == vi or not measure_matches(fact["measure"], header + " " + t["caption"], fact["thing"]):
        return []
    if (set(WORD.findall(header.casefold())) & {"rank", "ranking", "change", "growth"}) - set(WORD.findall(fact["measure"].casefold())):
        return []
    got = {}
    for cells in t["rows"]:
        for n in names:
            if n not in got and li < len(cells) and vi < len(cells) and _name_in(n, cells[li]) and number_of(cells[vi]) is not None:
                got[n] = (cells[vi].strip(), " | ".join(c for c in cells if c)[:200])
    when = year_of(t["caption"] + " " + header)
    base = {"url": docs[i]["url"], "title": docs[i]["title"], "unit": pick.unit or fact["unit"],
            "date": str(when) if when else fact["period"], "from_table": t["caption"] or header,
            "fact_identity": identity(fact)}
    if group:
        values = [number_of(v) for v, _ in got.values()]
        if len(values) < max(2, (len(names) + 1) // 2):
            return []
        mean = sum(values) / len(values)
        return [{**base, "item": group, "value": f"{mean:,.1f}", "computed": True,
                 "members": {k: v for k, (v, _) in got.items()},
                 "quote": f"{group}: unweighted mean of {len(values)} of {len(names)} members, computed from "
                          f"the column '{header}' of {docs[i]['title']}"}]
    return [{**base, "item": n, "value": v, "quote": q} for n, (v, q) in got.items()]


COLPICK = ("These tables come from pages already fetched. Pick the ONE table that lists many countries (or other "
           "units) with exactly the fact's measure, and two columns: label_column holds the country/unit names, "
           "value_column holds that measure (not a rank or change). If the fact names a subgroup (e.g. women, men, urban, "
           "a year), value_column must be the column for that subgroup. Copy column names exactly. unit only if the "
           "column or caption states it. If no table has it, return doc -1.")


def _key(label: str) -> str:
    label = re.sub(r"\[.*?\]|\(.*?\)|[*†‡]", " ", label or "")
    return " ".join(WORD.findall(label.casefold()))


def column_of(client, fact: dict, docs: list[dict]) -> tuple[dict, dict] | None:
    """One measure for many countries/units, straight from a ranking table: {key: (name, value)}, source."""
    cand = []
    for i, d in enumerate(docs):
        for j, t in enumerate(d.get("tables") or []):
            if len(t["rows"]) >= 12:
                cand.append((i, j, t))
    if not cand:
        return None
    shown = [{"doc": i, "table": j, "page": docs[i]["title"], "caption": t["caption"], "columns": t["columns"],
              "first_rows": t["rows"][:2]} for i, j, t in cand[:14]]
    try:
        pick = structured(client, RowPick, COLPICK, {"fact": describe_fact(fact), "tables": shown}, 300)
    except Exception:
        return None
    match = [(i, j, t) for i, j, t in cand if i == pick.doc and j == pick.table]
    if not match or pick.label_column not in match[0][2]["columns"] or pick.value_column not in match[0][2]["columns"]:
        return None
    i, j, t = match[0]
    li, vi = t["columns"].index(pick.label_column), t["columns"].index(pick.value_column)
    if li == vi or not measure_matches(fact["measure"], pick.value_column + " " + t["caption"] + " " + docs[i]["title"], ""):
        return None
    out = {}
    for cells in t["rows"]:
        if li < len(cells) and vi < len(cells):
            k, v = _key(cells[li]), number_of(cells[vi])
            if k and v is not None and k not in out:
                out[k] = (cells[li].strip(), v)
    if len(out) < 10:
        return None
    return out, {"title": docs[i]["title"], "url": docs[i]["url"], "column": pick.value_column, "unit": pick.unit,
                 "table": (i, j)}


def cross_section(client, item, docs: list[dict]) -> dict | None:
    """A relationship between two measures across countries: join two ranking tables by name and compute
    the correlation in Python (our own table, from the fetched pages)."""
    from . import charts
    import pandas as pd
    fs = [f for f in facts_of(item) if f["measure"]][:2]
    if len(fs) < 2:
        return None
    a, b = column_of(client, fs[0], docs), column_of(client, fs[1], docs)
    if not a or not b or (a[1]["table"] == b[1]["table"] and a[1]["column"] == b[1]["column"]):
        return None
    keys = [k for k in a[0] if k in b[0]]
    if len(keys) < 10:
        return None
    df = pd.DataFrame({"name": [a[0][k][0] for k in keys], "x": [a[0][k][1] for k in keys], "y": [b[0][k][1] for k in keys]})
    labels = [fs[0]["measure"], fs[1]["measure"]]
    if labels[0] == labels[1] or item.comparison != "relationship":
        labels = [f"{fs[0]['thing']} {fs[0]['measure']}".strip(), f"{fs[1]['thing']} {fs[1]['measure']}".strip()]
    try:
        out = charts.statistics(df, ["x", "y"], labels, "name", f"{labels[0]} vs {labels[1]}")
    except ValueError:
        return None
    if item.comparison != "relationship":
        # Same measure for two sides across many units: where is A above B, and by how much.
        gap = df["x"] - df["y"]
        above = int((gap > 0).sum())
        n = len(df)
        side = labels[0] if fs[0]["thing"] == fs[1]["thing"] else fs[0]["thing"]
        line = (f"{side} {'higher' if above > n / 2 else 'not higher'} than {labels[1] if side == labels[0] else fs[1]['thing']} in {above} of {n} "
                f"({100 * above / n:.0f}%); average gap {gap.mean():+,.1f}, median {gap.median():+,.1f}.")
        df = df.assign(gap=gap.round(2))
        low = df.sort_values("gap")
        out["line"] = line
        out["findings_override"] = [
            line,
            "Smallest gaps: " + ", ".join(f"{r.name} ({r.gap:+,.1f})" for r in low.head(3).itertuples()) + ".",
            "Largest gaps: " + ", ".join(f"{r.name} ({r.gap:+,.1f})" for r in low.tail(3).itertuples()) + "."]
    top = df.sort_values("x", ascending=False)
    findings = out.pop("findings_override", None) or [out["line"],
                "Highest " + labels[0] + ": " + ", ".join(f"{r.name} ({charts.number(r.x)}; {labels[1]} {charts.number(r.y)})" for r in top.head(3).itertuples()) + ".",
                "Lowest " + labels[0] + ": " + ", ".join(f"{r.name} ({charts.number(r.x)}; {labels[1]} {charts.number(r.y)})" for r in top.tail(3).itertuples()) + "."]
    sources = [a[1], b[1]]
    out.update({
        "kind": "read", "line": out["line"],
        "source": {"name": " + ".join(s["title"] for s in sources), "url": sources[0]["url"]},
        "quotes": [{"quote": f"Table column '{s['column']}'", "url": s["url"], "title": s["title"]} for s in sources],
        "facts": [{**f, "found": True} for f in fs],
        "data": {"columns": ["thing", labels[0], labels[1]] + (["gap"] if "gap" in df else []), "rows": df.values.tolist()},
        "analysis": {"findings": findings, "offers": [
            {"kind": "chart", "types": ["scatter"]},
            {"kind": "analysis", "name": "rank", "label": "Rank correlation (Spearman)"},
            {"kind": "drill", "label": f"{labels[0]} over time for the top countries",
             "question": f"how has {labels[0]} changed over time in {top.iloc[0]['name']}",
             "fetch": f"yearly {labels[0]} for {top.iloc[0]['name']}"}]},
        "layers": {"headline": out["line"], "found": [describe_fact(f) for f in fs], "not_found": [],
                   "searched": [s["title"] for s in sources], "suggestion": None},
        "caveats": out.get("caveats", []) + [f"Built from two tables, joined on {len(keys)} names: "
                                               + "; ".join(f"{s['title']} ({s['column']})" for s in sources) + "."],
        "receipts": [], "offers": [], "next": None})
    return out


@timed("second_pass")
def second_pass(client, item, missing: list[dict], http, monid=None) -> tuple[list[dict], list[str], dict]:
    """Fetch the pages whose tables hold the missing facts. Returns (docs, titles, groups)."""
    try:
        plan = structured(client, Second, SECOND, {"question": item.restatement,
                                                   "missing": [describe_fact(f) + (f" · {f['period']}" if f["period"] else "")
                                                               for f in missing]}, 500)
    except Exception:
        return [], [], {}
    titles = [t.strip() for t in plan.wikipedia if t.strip()][:4]
    searches = [q.strip() for q in plan.searches if q.strip()][:2]

    def web(q):
        # Any site with the numbers: Monid's free search, then its free fetch of the top results.
        try:
            res = monid.search(q, purpose="tables")
        except Exception:
            return []
        urls = list(dict.fromkeys(s["url"] for s in res.get("sources", []) if s.get("url")))[:3]
        return _pages(monid, urls) if urls else []

    pool = ThreadPoolExecutor(6)
    try:
        jobs = [pool.submit(_wiki_page, http, t) for t in titles]
        searched = [pool.submit(web, q) for q in searches] if monid is not None else []
        done, _ = wait(jobs + searched, timeout=20)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    docs = [j.result() for j in jobs if j in done and j.result()]
    for j in searched:
        if j in done:
            try:
                docs += [d for d in j.result() if d]
            except Exception:
                pass
    titles = titles + [f"web: {q}" for q in searches]
    lost = [t for t, j in zip(titles, jobs) if not (j in done and j.result())]
    if lost and monid is not None:
        # Wikipedia refused (rate limit): fetch the same articles through Monid's free page fetch.
        try:
            docs += _pages(monid, ["https://en.wikipedia.org/wiki/" + urlquote(t.replace(" ", "_"), safe="") for t in lost])
        except Exception:
            pass
    groups = {}
    for g in plan.groups:
        if g.members:
            for name in {g.thing.strip(), g.group.strip()} - {""}:
                groups[name] = [m for m in g.members if m.strip()]
    return docs, titles, groups


class FredSeries(Model):
    fact: int = -1
    series_id: str = ""


class FredPlan(Model):
    series: list[FredSeries] = Field(default_factory=list, max_length=4)


FRED = ("FRED (Federal Reserve Economic Data, St. Louis Fed) publishes free time series: prices and inflation, rents, "
        "wages and earnings, employment, interest rates, exchange rates, stock indexes, commodity and fuel prices, "
        "for the United States and many other countries. For each missing fact FRED covers, give its exact FRED series "
        "id (e.g. CPIAUCSL = US consumer price index). fact = the fact's index in missing. Only ids you are sure exist; "
        "skip facts FRED does not cover.")


def fred_rows(client, item, missing: list[dict]) -> list[dict]:
    """Official series straight from FRED's public CSV, one row per year (the year's average), in the asked window."""
    try:
        plan = structured(client, FredPlan, FRED, {"question": item.restatement,
                                                   "missing": [describe_fact(f) for f in missing]}, 300)
    except Exception:
        return []
    lo = item.time.start.year if item.time.start else None
    hi = item.time.end.year if item.time.end else None
    out = []
    for s in plan.series:
        sid = s.series_id.strip().upper()
        if not (0 <= s.fact < len(missing)) or not re.fullmatch(r"[A-Z0-9_]{2,30}", sid):
            continue
        fact = missing[s.fact]
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
        try:
            with _OPENER.open(Request(url, headers={"User-Agent": UA}), timeout=8) as r:
                body = r.read(3_000_000).decode("utf-8", "ignore")
        except Exception:
            continue
        years: dict[int, list[float]] = {}
        for line in body.splitlines()[1:]:
            parts = line.split(",")
            if len(parts) != 2 or not re.match(r"\d{4}-", parts[0]):
                continue
            try:
                years.setdefault(int(parts[0][:4]), []).append(float(unescape_numbers(parts[1])))
            except ValueError:
                continue
        if not years:
            continue
        last = max(years)
        first = lo or (last - 20)
        for y in sorted(years):
            if y < first or (hi and y > hi):
                continue
            v = sum(years[y]) / len(years[y])
            out.append({"item": fact["thing"] or sid, "date": str(y), "value": f"{v:.4g}" if abs(v) < 1e5 else f"{v:,.0f}",
                        "unit": fact["unit"], "url": f"https://fred.stlouisfed.org/series/{sid}", "title": f"FRED {sid}",
                        "quote": f"FRED series {sid}: {y} average of {len(years[y])} observations = {v:.6g}",
                        "from_table": f"FRED {sid}", "fact_identity": identity(fact)})
    return out


def _score(result) -> tuple:
    if not result:
        return (0, 0)
    return (result.get("status") == "answered", sum(1 for f in result.get("facts") or [] if f.get("found")))


@timed("reader")
def answer(client, question: str, item: Interpretation, http, monid=None, *, prefetched=None) -> dict | None:
    started = time.monotonic()
    result = _first_answer(client, question, item, http, monid, prefetched=prefetched)
    missing = [f for f in facts_of(item) if not any(s.get("found") and s.get("thing") == f["thing"] and
                                                     s.get("measure") == f["measure"] for s in (result or {}).get("facts") or [])]
    prior = (result or {}).pop("_docs", []) if result else []
    if not item or not missing or time.monotonic() - started > 95 or (result or {}).get("dig"):
        return result      # the dig already ran its own rounds on the gaps
    # FLOW 4 again: the first search missed. Go to the tables that hold these facts and build the table ourselves.
    fred: list[dict] = []
    docs, titles, groups = second_pass(client, item, missing, http, monid)
    stage = "choosing what to fetch" if not titles else ("fetching" if not docs else "reading the numbers")
    if len(missing) >= 2 and (item.comparison == "relationship" and len({f["thing"] for f in facts_of(item)}) <= 1
                              or item.comparison in ("versus", "lookup", "rank")):
        # Two measures (or one measure for two sides) across many countries/units: our own joined table.
        joined = cross_section(client, item, prior + docs)
        if joined:
            joined["tried"] = ((result or {}).get("tried") or []) + [f"Second look: {', '.join(titles)}"]
            return joined
    if fred and not docs:
        docs = prior[:1] or [{"url": fred[0]["url"], "title": fred[0]["title"], "text": fred[0]["quote"], "tables": []}]
    if not docs:
        return _stopped(result, stage)
    extra = list(fred)
    covered = {tuple(r["fact_identity"]) for r in fred}
    for f in [m for m in missing if identity(m) not in covered][:3]:
        group = f["thing"] if f["thing"] in groups else next(
            (g for g in groups if _name_in(g, f["thing"]) or _name_in(f["thing"], g)), None)
        if group:
            extra += entity_rows(client, f, groups[group], docs, group=f["thing"])
        else:
            extra += entity_rows(client, f, [f["thing"]], docs)
    again = answer_from_documents(client, question, item, prior + docs,
                                  ((result or {}).get("tried") or []) + [f"Second look: {', '.join(titles)}"]
                                  + ([f"FRED: {', '.join(sorted({r['title'] for r in fred}))}"] if fred else []), extra=extra)
    if again:
        again.pop("_docs", None)
    best = again if _score(again) > _score(result) else result
    return _stopped(best, stage) if best and best.get("status") != "answered" else best


def _stopped(result, stage: str):
    """Say which step of the second look failed, so a "not found" is never a black box."""
    if result and result.get("status") != "answered":
        result["failed_step"] = stage
        result.setdefault("layers", {})["failed_step"] = stage
        if result.get("line") and "Stopped at:" not in result["line"]:
            result["line"] = result["line"].rstrip(".") + f". Stopped at: {stage}."
    return result


def _first_answer(client, question: str, item: Interpretation, http, monid=None, *, prefetched=None) -> dict | None:
    # A complete comparison grounded in documents already fetched for this
    # exact question does not need another search/fetch cycle. Incomplete
    # comparisons still take the normal research path.
    if prefetched and item and item.comparison == "versus":
        docs = prefetched.get("documents", [])
        if docs:
            result = answer_from_documents(client, question, item, docs, ["Previously fetched source documents"])
            if result and result["status"] == "answered" and all(f["found"] for f in result.get("facts", [])):
                for receipt in prefetched.get("receipts", []):
                    if receipt not in result["receipts"]:
                        result["receipts"].append(receipt)
                return result
    if item and findings.enabled():
        # The research dig replaces the one-search retrieve: it pulls everything pertinent, then the
        # brain tries its NUMBERS path on the pages read and falls back to FINDINGS from the evidence.
        try:
            pile = findings.run(question, item)
        except Exception:  # noqa: BLE001 - a broken dig must not sink the question; the old retrieve still runs
            logging.getLogger(__name__).exception("dig failed")
            pile = None
        if pile is not None:
            docs, tried = pile.get("docs") or [], findings.tried(pile)
            from . import workbench
            try:
                bench = workbench.build(question, item, pile)
            except Exception:  # noqa: BLE001 - no usable data plan; the evidence still answers
                logging.getLogger(__name__).exception("workbench failed")
                bench = None
            result = None
            if not bench and docs:
                result = answer_from_documents(client, question, item, docs, tried)
            complete = bool(result and result.get("status") == "answered"
                            and all(f.get("found") for f in result.get("facts") or []))
            if not complete:
                partial = result if result and result.get("status") == "answered" else None
                result = findings.answer(client, question, item, pile, bench) or partial or findings.inconclusive(question, item, pile)
            result["dig"] = findings.view(pile)
            result["_docs"] = docs
            return result
    docs, tried = retrieve(client, question, item, http, monid)
    result = answer_from_documents(client, question, item, docs, tried)
    if result is not None:
        result["_docs"] = docs
    return result


class Pick(Model):
    doc: int = -1
    table: int = -1
    time_column: str = ""
    value_column: str = ""
    unit: str = ""


PICK = ("These tables come from pages already fetched. Choose the ONE table and two columns that give the series this "
        "fact needs: time_column holds years or dates, value_column holds exactly the fact's measure for the fact's thing "
        "(not a percentage change, rank or a different measure). Copy the column names exactly. unit only if the column "
        "or caption states it. If no table holds that measure for that thing, return doc -1.")


def wants_series(item) -> bool:
    if not item:
        return False
    # A claim relating two measures ("Bitcoin protects you from inflation") needs both series over time.
    if item.comparison in ("over time", "relationship") or item.shape == "over time":
        return True
    s, e = item.time.start, item.time.end
    return bool(s and e and (e.year - s.year) >= 2)


def series_rows(client, item, docs: list[dict]) -> list[dict]:
    """Every value in the asked window from the table the model picks, per fact. Same table, same values, every run."""
    candidates = series_tables(docs)
    if not candidates:
        return []
    lo = item.time.start.year if item.time.start else None
    hi = item.time.end.year if item.time.end else None
    shown = [{"doc": i, "table": j, "page": docs[i]["title"], "caption": t["caption"], "columns": t["columns"],
              "first_rows": t["rows"][:3], "last_rows": t["rows"][-2:]} for i, j, t in candidates[:12]]
    out = []
    for fact in facts_of(item)[:3]:
        try:
            pick = structured(client, Pick, PICK, {"fact": describe_fact(fact), "period": fact["period"], "tables": shown}, 300)
        except Exception:
            continue
        match = [(i, j, t) for i, j, t in candidates if i == pick.doc and j == pick.table]
        if not match or pick.time_column not in match[0][2]["columns"] or pick.value_column not in match[0][2]["columns"]:
            continue
        i, j, t = match[0]
        ti, vi = t["columns"].index(pick.time_column), t["columns"].index(pick.value_column)
        header = pick.value_column
        caption = t["caption"]
        own = _own_article(fact["thing"], docs[i]["title"], docs[i]["url"])
        subject = fact["thing"].casefold()
        subject_ok = not subject or own or subject in header.casefold()
        neutral = header.strip().casefold() in {"value", "total", "count", "pop.", subject}
        if ti == vi or not subject_ok or not (measure_matches(fact["measure"], header, fact["thing"]) or
                (neutral and measure_matches(fact["measure"], caption, fact["thing"]))):
            continue
        derived = {"rank", "ranking", "change", "growth", "rate", "share", "percentage", "percent"}
        if (set(WORD.findall(header.casefold())) & derived) - set(WORD.findall(fact["measure"].casefold())):
            continue
        if pick.unit and not re.search(r"(?<!\w)" + re.escape(pick.unit) + r"(?!\w)", header + " " + caption, re.I):
            continue
        seen = set()
        for cells in t["rows"]:
            year, value = year_of(cells[ti]), cells[vi].strip()
            if year is None or number_of(value) is None or year in seen:
                continue
            if (lo and year < lo) or (hi and year > hi):
                continue
            seen.add(year)
            out.append({"item": fact["thing"] or docs[i]["title"], "date": cells[ti].strip(), "value": value,
                        "unit": pick.unit, "quote": " | ".join(c for c in cells if c)[:300],
                        "url": docs[i]["url"], "title": docs[i]["title"], "from_table": t["caption"] or pick.value_column,
                        "fact_identity": identity(fact)})
    return out if len(out) >= 3 else []


@timed("documents")
def answer_from_documents(client, question, item, docs, tried, extra=None) -> dict | None:
    if not docs:
        return None
    direct = literal_count_rows(item, question, docs)
    series = series_rows(client, item, docs) if wants_series(item) and not direct else []
    rows = series or direct or read(client, question, item, docs)
    rows = rows + [r for r in (extra or []) if r not in rows]
    found, missing, rows = by_fact(item, rows)
    facts_state = [{**f, "found": f in found} for f in found + missing]
    if not rows:
        line = not_found_line(missing, docs, partial=False)
        return {"status": "missing", "tried": tried, "pages": [d["title"] for d in docs], "facts": facts_state,
                "line": line, "options": [],
                "layers": {"headline": line.split(" in the pages I read")[0] + ".", "found": [],
                           "not_found": [describe_fact(f) for f in missing], "searched": tried + [d["title"] for d in docs],
                           "suggestion": None}}
    versus = bool(item and item.comparison == "versus")
    # Keep source qualifiers and scope; a plain sentence is used only when every number in it comes from the rows.
    line = " ".join((r["item"] + ": " if versus and _labelled_count(item, r["quote"]) == r["value"] and _named_article(r["item"], r["title"], r["url"]) else "")
                    + "“" + r["quote"] + "”" for r in rows) if versus else None
    if direct and len(rows) == 2:
        a, b = sorted(rows, key=lambda r: int(r["value"].replace(",", "")), reverse=True)
        gap = int(a["value"].replace(",", "")) - int(b["value"].replace(",", ""))
        line = "; ".join(f"{r['item']}: {r['value']}" for r in rows) + "."
        line += f" {a['item']} has {gap:,} more in these published counts." if gap else " The published counts are equal."
    else:
        allowed = set().union(*(_numbers(r["value"] + " " + r["quote"] + " " + r["date"]) for r in rows)) | _numbers(question)
        try:
            said = structured(client, Say, SAY, {"question": question, "missing": [describe_fact(f) for f in missing],
                                                 "rows": [{k: r[k] for k in ("item", "date", "value", "unit", "quote")} for r in rows]}, 400).line.strip()
            if said and _numbers(said) <= allowed and not SELF_CORRECT.search(said):
                line = said
        except Exception:  # the quoted line or the plain list stands when no checked sentence is available
            pass
        line = line or _fallback(rows)
    caveats = [f"Read from {len({r['url'] for r in rows})} page(s); extracted values were checked against source text; check the scope and context."]
    if series:
        caveats[0] = f"Every value in the window read from one table on {rows[0]['title']} ({len(rows)} readings)."
    headline = line
    if missing:
        gap = not_found_line(missing, docs, partial=True)
        line = line.rstrip() + " " + gap
        caveats.insert(0, gap)
    first = rows[0]
    if versus:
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
    layers = {"headline": headline, "found": [describe_fact(f) for f in found],
              "not_found": [describe_fact(f) for f in missing], "searched": tried + [d["title"] for d in docs],
              "suggestion": None}
    # A phrase the model wrote twice in a row ("above sea level above sea level") is said once.
    line = re.sub(r"\b((?:\w+\s+){1,4}\w+)\s+\1\b", r"\1", line)
    return {"status": "answered", "line": line, "kind": "read", "receipts": receipts, "facts": facts_state, "layers": layers,
            "evidence": "“" + first["quote"][:300] + "”",
            "quotes": [{"quote": r["quote"][:300], "url": r["url"], "title": r["title"]} for r in rows[:8]],
            "source": {"name": first["title"], "url": first["url"]},
            "offers": [], "caveats": caveats,
            "table": {"columns": table_columns, "rows": table_rows},
            "rows": rows, "tried": tried, "next": None}   # analysis.enrich adds data, chart, analysis and next
