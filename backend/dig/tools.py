"""Search and fetch for the dig. Every attempt is logged with its outcome, so a page we could not
read always says why (blocked, empty, timeout, budget) instead of silently disappearing.

Paid Monid calls (Google results, page fetch through a browser) are capped per question.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
import csv
import io
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import urllib.request
from pathlib import Path

from brain.reader import _direct, _strip, trusted
from evidence.monid import MonidClient, public_url

UA = "Breakpoint/1.0 (research dig; public data)"

# Paid endpoints we use, with the price Monid quoted when they were inspected (USD per call).
FAST = ("parallel", "/search", 0.001)           # up to 3 queries in one call, about 4 s; Google takes 6-20 s
READ = ("parallel", "/extract", 0.001)          # per page read; a whole batch comes back in about 4 s
GOOGLE = ("litescrape", "/google/search", 0.00015)
PAGE = ("litescrape", "/web/fetch", 0.00015)
PAGE2 = ("dataforseo", "/onpage/content-parsing", 0.00015)

CACHE = Path(os.getenv("DIG_CACHE_DIR") or (Path(tempfile.gettempdir()) / "breakpoint-dig"))


def _cached_get(name: str, url: str, max_age_s: float = 7 * 86400) -> bytes:
    """Big, slow-changing catalogues (World Bank indicator list, OWID sitemap) are kept on disk for a week."""
    f = CACHE / name
    if f.exists() and time.time() - f.stat().st_mtime < max_age_s:
        return f.read_bytes()
    data = _get(url, 60, 40_000_000)
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return data


def _monid_key() -> str:
    key = os.getenv("MONID_API_KEY", "")
    if not key:
        f = Path.home() / ".config" / "breakpoint" / "monid.key"
        key = f.read_text().strip() if f.exists() else ""
    return key


class Budget:
    """Spend meter for one question. Stops paid calls at the cap; never raises past it."""

    def __init__(self, cap_usd: float = 0.02):
        self.cap, self.spent, self.calls = cap_usd, 0.0, 0
        self.lock = threading.Lock()
        self.halted = ""

    def take(self, price: float) -> bool:
        with self.lock:
            if self.halted or self.spent + price > self.cap:
                return False
            self.spent += price
            self.calls += 1
            return True

    def settle(self, reserved: float, actual) -> None:
        """Correct the reservation with Monid's reported cost; halt paid calls if it was higher than quoted."""
        if not isinstance(actual, (int, float)):
            return
        with self.lock:
            self.spent += actual - reserved
            if actual > reserved * 1.05:
                self.halted = f"cost {actual} above quoted {reserved}"


# Monid drops connections past about eight at once, so slow page loaders never take the fast calls' places.
_QUICK, _SLOW = threading.BoundedSemaphore(4), threading.BoundedSemaphore(3)
_SCHOLAR = threading.BoundedSemaphore(2)         # OpenAlex refuses bursts


def _paid(budget: Budget, endpoint: tuple, inputs: dict, timeout: float = 60, units: int = 1):
    provider, path, price = endpoint
    price *= units
    key = _monid_key()
    if not key or not budget.take(price):
        return None
    try:
        req = urllib.request.Request("https://api.monid.ai/v1/run",
                                     data=json.dumps({"provider": provider, "endpoint": path, "input": inputs}).encode(),
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with (_QUICK if provider == "parallel" else _SLOW), urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.load(r)
    except Exception:  # noqa: BLE001 - a timed-out call is not billed by the provider
        budget.settle(price, 0.0)
        return None
    budget.settle(price, (out.get("cost") or {}).get("value"))
    if out.get("status") != "COMPLETED":
        return None
    return out.get("output") if isinstance(out.get("output"), (dict, list)) else None


_FREE = threading.local()


def _free() -> MonidClient:
    if not getattr(_FREE, "client", None):
        _FREE.client = MonidClient(key=_monid_key())
    return _FREE.client


def _get(url: str, timeout: float = 20, limit: int = 6_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(s).lower()) if len(w) > 2}


# ------------------------------------------------------------------ searches

def google(q: str, budget: Budget, **_) -> list[dict]:
    out = _paid(budget, GOOGLE, {"queryParams": {"q": q, "num": 10}})
    if not isinstance(out, dict):
        return web_free(q)
    found = [{"tool": "google", "title": r.get("title") or r.get("link"), "url": r.get("link"),
              "snippet": r.get("snippet") or ""} for r in out.get("organic_results") or [] if public_url(r.get("link") or "")]
    return found[:8] or web_free(q)


def web(queries: list[str], goal: str, budget: Budget) -> list[dict]:
    """One worker's web queries in one call. Falls back to Google, then the free search."""
    out = _paid(budget, FAST, {"body": {"objective": goal[:400] or queries[0], "search_queries": queries[:3], "mode": "fast"}}, 15)
    found = []
    for r in (out.get("results") or []) if isinstance(out, dict) else []:
        if public_url(r.get("url") or ""):
            found.append({"tool": "web", "title": r.get("title") or r["url"], "url": r["url"],
                          "snippet": re.sub(r"\s+", " ", " ".join(str(e) for e in r.get("excerpts") or []))[:500]})
    return found or google(queries[0], budget)


def web_free(q: str, *_, **__) -> list[dict]:
    with _SLOW:
        res = _free().search(q, purpose="research")
    return [{"tool": "web", "title": s.get("title") or s["url"], "url": s["url"], "snippet": s.get("snippet") or ""}
            for s in res.get("sources", [])[:6]]


def wikipedia(q: str, *_, **__) -> list[dict]:
    p = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q, "srlimit": 3, "format": "json"})
    hits = (json.loads(_get("https://en.wikipedia.org/w/api.php?" + p)).get("query") or {}).get("search") or []
    return [{"tool": "wikipedia", "title": h["title"], "snippet": _strip(h.get("snippet", "")),
             "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(h["title"].replace(" ", "_"))} for h in hits]


def _abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    return " ".join(w for _, w in sorted((i, w) for w, idx in inv.items() for i in idx))


def openalex(q: str, *_, **__) -> list[dict]:
    p = urllib.parse.urlencode({"search": q, "per-page": 6, "filter": "has_abstract:true",
                                "select": "id,doi,title,publication_year,cited_by_count,abstract_inverted_index,primary_location"})
    out = []
    with _SCHOLAR:
        raw = _get("https://api.openalex.org/works?" + p, 10)
    for w in json.loads(raw).get("results", []):
        text = _abstract(w.get("abstract_inverted_index"))
        venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        title = f"{w.get('title')} ({w.get('publication_year')}{', ' + venue if venue else ''}; cited {w.get('cited_by_count')})"
        out.append({"tool": "openalex", "title": title, "url": w.get("doi") or w["id"], "snippet": text[:300],
                    "doc": {"text": f"{title}. Abstract: {text}", "kind": "abstract only"}})
    return out


_WB: dict[str, str] = {}
_WB_LOCK = threading.Lock()


def wb_catalogue() -> dict[str, str]:
    with _WB_LOCK:
        if not _WB:
            rows = json.loads(_cached_get("wb_indicators.json", "https://api.worldbank.org/v2/indicator?format=json&per_page=30000&source=2"))[1]
            _WB.update({r["id"]: r["name"] for r in rows})
    return _WB


def worldbank(q: str, *_, countries=None, **__) -> list[dict]:
    wb_catalogue()
    want = _words(q)
    best = sorted(_WB.items(), key=lambda kv: -len(want & _words(kv[1])))[:2]
    codes = ";".join(c.upper() for c in (countries or []) if re.fullmatch(r"[A-Za-z]{3}", str(c))) or "WLD"
    out = []
    for ind, name in best:
        if len(want & _words(name)) < 2:
            continue
        url = f"https://api.worldbank.org/v2/country/{codes}/indicator/{ind}?format=json&per_page=500&date=1990:2026"
        try:
            data = json.loads(_get(url))
            lines = [f"{d['country']['value']} | {d['date']} | {d['value']}" for d in (data[1] or []) if d.get("value") is not None]
        except Exception:  # noqa: BLE001
            continue
        if lines:
            out.append({"tool": "worldbank", "title": f"World Bank: {name} ({codes})", "url": url, "snippet": "; ".join(lines[:3]),
                        "doc": {"text": f"World Bank indicator {ind}: {name}\ncountry | year | value\n" + "\n".join(lines), "kind": "data"}})
    return out


_OWID: list[str] = []
_OWID_LOCK = threading.Lock()


def owid_catalogue() -> list[str]:
    with _OWID_LOCK:
        if not _OWID:
            xml = _cached_get("owid_sitemap.xml", "https://ourworldindata.org/sitemap.xml").decode("utf-8", "ignore")
            _OWID.extend(dict.fromkeys(re.findall(r"https://ourworldindata\.org/grapher/([a-z0-9-]+)", xml)))
    return _OWID


def owid(q: str, *_, countries=None, **__) -> list[dict]:
    owid_catalogue()
    want = _words(q)
    best = sorted(_OWID, key=lambda s: -len(want & set(s.split("-"))))[:2]
    out = []
    for slug in best:
        if len(want & set(slug.split("-"))) < 2:
            continue
        url = f"https://ourworldindata.org/grapher/{slug}.csv"
        try:
            rows = list(csv.reader(io.StringIO(_get(url).decode("utf-8", "ignore"))))
        except Exception:  # noqa: BLE001
            continue
        head, body = rows[0], rows[1:]
        names = {str(c).lower() for c in (countries or [])}
        if names:
            body = [r for r in body if r and (r[0].lower() in names or (len(r) > 1 and r[1].lower() in names))] or body
        out.append({"tool": "owid", "title": f"Our World in Data: {slug.replace('-', ' ')}", "url": url,
                    "snippet": " | ".join(head), "doc": {"text": " | ".join(head) + "\n" + "\n".join(" | ".join(r) for r in body[-400:]), "kind": "data"}})
    return out


def fred(q: str, *_, **__) -> list[dict]:
    """q is a FRED series id the model names (e.g. from a FRED page it read). A wrong id simply returns nothing."""
    sid = re.sub(r"[^A-Za-z0-9_]", "", q)[:40]
    if not sid:
        return []
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
    try:
        text = _get(url).decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return []
    lines = text.strip().splitlines()
    if len(lines) < 3 or "," not in lines[0]:
        return []
    return [{"tool": "fred", "title": f"FRED series {sid}", "url": f"https://fred.stlouisfed.org/series/{sid}",
             "snippet": lines[0], "doc": {"text": f"FRED series {sid}\n" + "\n".join(lines[:1] + lines[-480:]), "kind": "data"}}]


SEARCH = {"google": google, "web": web_free, "wikipedia": wikipedia, "openalex": openalex,
          "worldbank": worldbank, "owid": owid, "fred": fred}


def page_key(url: str) -> str:
    """One key per page, whatever the scheme, www, tracking tags or trailing slash."""
    u = urllib.parse.urlsplit(url.strip())
    query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(u.query)
                                    if not re.match(r"utm_|fbclid|gclid|ref$|source$", k.lower())])
    return (u.hostname or "").lower().removeprefix("www.") + u.path.rstrip("/").lower() + ("?" + query if query else "")


def search_web(queries: list[str], goal: str, budget: Budget) -> tuple[list[dict], str]:
    try:
        return web(queries, goal, budget), ""
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {str(exc)[:120]}"


def search(tool: str, query: str, budget: Budget, countries=None) -> tuple[list[dict], str]:
    fn = SEARCH.get(tool)
    if not fn:
        return [], f"unknown tool {tool}"
    try:
        return fn(query, budget, countries=countries) or [], ""
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {str(exc)[:120]}"


# ------------------------------------------------------------------ fetch

def _markdown_text(md: str) -> str:
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", md)            # images
    md = re.sub(r"\[([^\]]*)\]\((?:[^()]|\([^)]*\))*\)", r"\1", md)   # links -> their text
    return re.sub(r"[ \t]+", " ", unescape_numbers(md))


def markdown_tables(md: str, limit: int = 15) -> list[dict]:
    """Pipe tables in a markdown page, in the same shape as brain.tables.tables()."""
    out, block = [], []

    def cells(line):
        return [re.sub(r"[*_`]", "", c).strip() for c in line.strip().strip("|").split("|")]
    for line in unescape_numbers(md).split("\n") + [""]:
        if line.count("|") >= 2:
            block.append(line)
            continue
        rows = [cells(b) for b in block]
        split = next((i for i, r in enumerate(rows) if r and all(re.fullmatch(r":?-{2,}:?", c) for c in r)), None)
        if split and len(rows) - split > 2:
            head = rows[split - 1]
            body = [(r + [""] * len(head))[:len(head)] for r in rows[split + 1:]]
            out.append({"caption": "", "columns": [c or f"col{i + 1}" for i, c in enumerate(head)], "rows": body[:400]})
        block = []
    return out[:limit]


def _flatten(node) -> list[str]:
    """All 'text' strings in a nested content-parsing result, in page order."""
    out = []
    if isinstance(node, dict):
        if isinstance(node.get("text"), str):
            out.append(node["text"])
        for k, v in node.items():
            if k != "text":
                out += _flatten(v)
    elif isinstance(node, list):
        for v in node:
            out += _flatten(v)
    return out


def _via_direct(url: str) -> tuple[str, dict | None]:
    if not trusted(url) or url.lower().split("?")[0].endswith(".pdf"):
        return "direct", None
    page = _direct(url)
    return "direct", ({"url": page["url"], "title": page.get("title"), "text": page["text"], "tables": page.get("tables") or [], "kind": "page"}
                      if page and len(page["text"]) > 400 else None)


def _via_browser(url: str, budget: Budget) -> tuple[str, dict | None]:
    out = _paid(budget, PAGE, {"queryParams": {"timeout": 15}, "body": {"url": url, "remove_overlay": True}}, timeout=20)
    if not isinstance(out, dict) or out.get("target_status") not in (None, 200):
        return "browser", None
    text = _markdown_text(str(out.get("content") or ""))
    return "browser", ({"url": out.get("final_url") or url, "title": out.get("title"), "text": text[:200000], "tables": markdown_tables(text),
                        "kind": "pdf" if out.get("num_pages") else "page"} if len(text) > 400 else None)


def _via_parser(url: str, budget: Budget) -> tuple[str, dict | None]:
    out = _paid(budget, PAGE2, {"body": {"url": url}}, timeout=20)
    tasks = out if isinstance(out, list) else ((out.get("result") or out.get("tasks") or [out]) if isinstance(out, dict) else [])
    items = [i for t in tasks if isinstance(t, dict) for i in (t.get("items") or [])]
    item = next((i for i in items if isinstance(i, dict) and i.get("status_code") in (None, 200)), None)
    if not item:
        return "parser", None
    text = "\n".join(_flatten(item.get("page_content") or {}))
    return "parser", ({"url": url, "title": None, "text": text[:200000], "kind": "page"} if len(text) > 400 else None)


def extract(urls: list[str], goal: str, budget: Budget) -> dict[str, dict]:
    """Several pages in one call, as {page_key: document}. Pages it could not read are left out."""
    urls = [u for u in urls if public_url(u)][:20]
    if not urls:
        return {}
    out = _paid(budget, READ, {"body": {"urls": urls, "objective": goal[:400] or "statistics", "advanced_settings": {
        "full_content": {"max_chars_per_result": 120000}, "fetch_policy": {"timeout_seconds": 12}}}}, 20, units=len(urls))
    docs = {}
    for r in (out.get("results") or []) if isinstance(out, dict) else []:
        md = str(r.get("full_content") or "")
        if len(md) > 400 and r.get("url"):
            docs[page_key(r["url"])] = {"url": r["url"], "title": r.get("title"), "text": _markdown_text(md), "tables": markdown_tables(md),
                                        "kind": "pdf" if r["url"].lower().split("?")[0].endswith(".pdf") else "page"}
    return docs


def fetch(result: dict, budget: Budget, timeout: float = 30) -> tuple[dict | None, list[str]]:
    """Open one result. Data already returned by an API is used as is. Otherwise three endpoints race:
    a direct fetch (allow-listed official/reference hosts only), Monid's browser fetch (PDFs, overlays,
    bot checks) and Monid's content parser; the first readable page wins. Monid's free fetch is the last
    resort. Returns the document (or None) and what each attempt did."""
    url = result["url"]
    if result.get("doc"):
        return {**result, "text": result["doc"]["text"], "kind": result["doc"].get("kind", "data")}, ["api: ok"]
    if not public_url(url):
        return None, ["not a public URL"]
    tried: list[str] = []
    pool = ThreadPoolExecutor(3)
    try:
        jobs = {pool.submit(_via_direct, url)}
        early, _ = wait(jobs, timeout=2.5)      # a trusted page that answers at once needs no paid call
        quick = next((j.result()[1] for j in early if j.exception() is None and j.result()[1]), None)
        if quick:
            return {**result, **{k: v for k, v in quick.items() if v}}, ["direct: ok"]
        if not budget.halted and budget.spent < budget.cap:
            jobs |= {pool.submit(_via_browser, url, budget), pool.submit(_via_parser, url, budget)}
        end = time.monotonic() + timeout
        while jobs and time.monotonic() < end:
            done, jobs = wait(jobs, timeout=max(0, end - time.monotonic()), return_when=FIRST_COMPLETED)
            for j in done:
                try:
                    via, doc = j.result()
                except Exception:  # noqa: BLE001
                    via, doc = "endpoint", None
                if doc:
                    return {**result, **{k: v for k, v in doc.items() if v}}, tried + [f"{via}: ok"]
                tried.append(f"{via}: failed")
        if jobs:
            tried.append("paid endpoints: timed out")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if budget.halted or budget.spent >= budget.cap:
        tried.append("budget used up")
        try:                                  # the free reader is rate limited, so only when nothing else is left
            docs = _free().fetch([url], prose=True).get("documents") or []
            text = _strip(docs[0].get("text") or "") if docs else ""
            if len(text) > 400:
                return {**result, "url": docs[0].get("final_url") or url, "text": text, "kind": "page"}, tried + ["free fetch: ok"]
        except Exception as exc:  # noqa: BLE001
            tried.append(f"free fetch: {type(exc).__name__}")
    return None, tried


def warm() -> None:
    """Load the big catalogues (World Bank indicator list, OWID chart list) before the first question."""
    for fn in (lambda: worldbank("population total"), lambda: owid("life expectancy"),
               lambda: _cached_get("wb_countries.json", "https://api.worldbank.org/v2/country?format=json&per_page=400")):
        try:
            fn()
        except Exception:  # noqa: BLE001 - warming is best effort
            pass

