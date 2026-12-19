"""Search and fetch for the dig. Every attempt is logged with its outcome, so a page we could not
read always says why (blocked, empty, timeout, budget) instead of silently disappearing.

Paid Monid calls (Google results, page fetch through a browser) are capped per question.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from brain.reader import _direct, _strip, trusted
from evidence.monid import MonidClient, public_url

UA = "Breakpoint/1.0 (research dig; public data)"

# Paid endpoints we use, with the price Monid quoted when they were inspected (USD per call).
GOOGLE = ("litescrape", "/google/search", 0.00015)
PAGE = ("litescrape", "/web/fetch", 0.00015)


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


def _paid(budget: Budget, endpoint: tuple, inputs: dict, timeout: float = 60) -> dict | None:
    provider, path, price = endpoint
    key = _monid_key()
    if not key or not budget.take(price):
        return None
    try:
        req = urllib.request.Request("https://api.monid.ai/v1/run",
                                     data=json.dumps({"provider": provider, "endpoint": path, "input": inputs}).encode(),
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.load(r)
    except Exception:  # noqa: BLE001 - a timed-out call is not billed by the provider
        budget.settle(price, 0.0)
        return None
    budget.settle(price, (out.get("cost") or {}).get("value"))
    if out.get("status") != "COMPLETED":
        return None
    return out.get("output") if isinstance(out.get("output"), dict) else None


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
    if out is None:
        return web_free(q)
    found = [{"tool": "google", "title": r.get("title") or r.get("link"), "url": r.get("link"),
              "snippet": r.get("snippet") or ""} for r in out.get("organic_results") or [] if public_url(r.get("link") or "")]
    return found[:8] or web_free(q)


def web_free(q: str, *_, **__) -> list[dict]:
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
    for w in json.loads(_get("https://api.openalex.org/works?" + p)).get("results", []):
        text = _abstract(w.get("abstract_inverted_index"))
        venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        title = f"{w.get('title')} ({w.get('publication_year')}{', ' + venue if venue else ''}; cited {w.get('cited_by_count')})"
        out.append({"tool": "openalex", "title": title, "url": w.get("doi") or w["id"], "snippet": text[:300],
                    "doc": {"text": f"{title}. Abstract: {text}", "kind": "abstract only"}})
    return out


_WB: dict[str, str] = {}
_WB_LOCK = threading.Lock()


def worldbank(q: str, *_, countries=None, **__) -> list[dict]:
    with _WB_LOCK:
        if not _WB:
            rows = json.loads(_get("https://api.worldbank.org/v2/indicator?format=json&per_page=30000&source=2", 60))[1]
            _WB.update({r["id"]: r["name"] for r in rows})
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


def owid(q: str, *_, countries=None, **__) -> list[dict]:
    with _OWID_LOCK:
        if not _OWID:
            xml = _get("https://ourworldindata.org/sitemap.xml", 60).decode("utf-8", "ignore")
            _OWID.extend(dict.fromkeys(re.findall(r"https://ourworldindata\.org/grapher/([a-z0-9-]+)", xml)))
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
    return re.sub(r"[ \t]+", " ", md)


def fetch(result: dict, budget: Budget) -> tuple[dict | None, list[str]]:
    """Open one result. Tries, in order: data already returned by an API; a direct fetch (allow-listed
    official/reference hosts only); Monid's paid browser fetch (handles PDFs, overlays, bot checks);
    Monid's free fetch. Returns the document (or None) and what each attempt did."""
    url, tried = result["url"], []
    if result.get("doc"):
        return {**result, "text": result["doc"]["text"], "kind": result["doc"].get("kind", "data")}, ["api: ok"]
    if not public_url(url):
        return None, ["not a public URL"]
    if trusted(url) and not url.lower().split("?")[0].endswith(".pdf"):
        page = _direct(url)
        if page and len(page["text"]) > 400:
            return {**result, "url": page["url"], "text": page["text"], "kind": "page"}, ["direct: ok"]
        tried.append("direct: failed or blocked")
    out = _paid(budget, PAGE, {"queryParams": {"timeout": 40}, "body": {"url": url, "remove_overlay": True}}, timeout=55)
    if out is None:
        tried.append("browser fetch: " + ("budget used up" if budget.halted or budget.spent >= budget.cap else "failed"))
    else:
        text = _markdown_text(str(out.get("content") or ""))
        status = out.get("target_status")
        if len(text) > 400 and (status in (None, 200)):
            kind = "pdf" if out.get("num_pages") else "page"
            return {**result, "url": out.get("final_url") or url, "title": out.get("title") or result["title"],
                    "text": text[:200000], "kind": kind}, tried + ["browser fetch: ok"]
        tried.append(f"browser fetch: empty or HTTP {status}")
    try:
        got = _free().fetch([url], prose=True)
        docs = got.get("documents") or []
        text = _strip(docs[0].get("text") or "") if docs else ""
        if len(text) > 400:
            return {**result, "url": docs[0].get("final_url") or url, "text": text, "kind": "page"}, tried + ["free fetch: ok"]
        tried.append("free fetch: empty")
    except Exception as exc:  # noqa: BLE001
        tried.append(f"free fetch: {type(exc).__name__}")
    return None, tried
