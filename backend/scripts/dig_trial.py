"""Standalone dig trial (104 "MODEL TEST, FIRST"): one model, the same dig tools, the same claims.

Not part of the brain. Run locally:
    uv run python scripts/dig_trial.py --model deepseek/deepseek-v4.1-flash-1017 --out trial_deepseek.json
Keys are read from ~/.config/breakpoint/{llm,monid}.key and never printed.

Flow per claim (the owner's "as-pertinent" design):
  1. NEEDS  - the model lists every piece of evidence that would confirm or break the claim,
              and which tools/queries would find each one.
  2. SEARCH - Python runs those searches (Monid free web, Wikipedia, OpenAlex, World Bank, OWID).
  3. PICK   - the model picks the results worth opening.
  4. FETCH  - Python opens them.
  5. READ   - the model writes evidence records; Python keeps only records whose
              supporting_passage really is on the fetched page.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain.reader import _direct, _strip, trusted  # noqa: E402
from evidence.monid import MonidClient, public_url  # noqa: E402

CFG = Path.home() / ".config" / "breakpoint"
BASE = "https://api.fortytwo.network/v1"
UA = "breakpoint-dig-trial/0.1"

CLAIMS = [
    "Drinking coffee every day lowers your risk of dying early",
    "Working from home makes people less productive",
    "Japan's population has been falling every year for over a decade",
    "Rent has risen faster than wages in the UK over the last ten years",
    "Video games make more money than the movie industry",
    "The three-point shot has taken over the NBA since 2010",
]

# ------------------------------------------------------------------ model

def chat(model: str, system: str, payload: dict, max_tokens: int = 2500) -> dict:
    body = {"model": model, "response_format": {"type": "json_object"}, "reasoning_effort": "none",
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system + " Reply with one JSON object only."},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
    key = (CFG / "llm.key").read_text().strip()
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.load(r)
            text = out["choices"][0]["message"].get("content") or ""
            text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
            return json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception as exc:  # noqa: BLE001 - a trial records failures, it does not crash
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"model failed: {type(last).__name__}: {str(last)[:200]}")


NEEDS = ("You plan research for a claim checker. Do NOT answer the claim. Ask: what does this need? "
         "If breakpoint_reading is given, start from it: it is how Breakpoint understood the question; the area_playbook says where this area's data usually lives. "
         "List every piece of evidence that would confirm OR break the claim (the measured variable, where, "
         "when, compared with what). For each need give routes: tool + query. Tools: "
         "web (general web search: articles, reports, official releases, news; write the query an expert would type), "
         "openalex (scholarly papers: query of the measured variable and study design), "
         "wikipedia (an article title or search phrase), "
         "worldbank (indicator name in plain words + ISO3 country codes), "
         "owid (Our World in Data chart topic in plain words + optional country name). "
         "Use only the tools that fit. JSON: {\"mode\": \"numbers\"|\"findings\", \"needs\": [{\"evidence\": str, "
         "\"would_break_if\": str, \"routes\": [{\"tool\": str, \"query\": str, \"countries\": [str]}]}]}. "
         "At most 6 needs, at most 3 routes each.")

PICK = ("You choose which search results to open for evidence. Given the claim, the evidence needs and numbered "
        "search results, pick up to 8 results most likely to hold the original data, official statistics, "
        "studies or credible reporting for those needs. Prefer original producers over aggregators, and cover "
        "different needs and both sides. JSON: {\"open\": [result numbers]}.")

READ = ("Read the page and write evidence records for the claim. Use ONLY this page. Each record: "
        "finding (one plain sentence), supporting_passage (an exact contiguous copy of 1-3 sentences or one table "
        "row from the page, character for character), measured_variable, values (numbers as written, or []), "
        "units, sample_size, methodology, conditions (place/time/population), limitations, relevance "
        "(high|medium|low), supports_or_contradicts (supports|contradicts|mixed|null), need (index of the evidence "
        "need it serves). Unknown fields = null. Never use outside knowledge, never invent numbers. "
        "If the page holds nothing pertinent return no records. JSON: {\"records\": [...]} (at most 6).")

# ------------------------------------------------------------------ tools

def http_get(url: str, timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(4_000_000)


MONID = None


def monid() -> MonidClient:
    global MONID
    if MONID is None:
        MONID = MonidClient(key=(CFG / "monid.key").read_text().strip())
    return MONID


def t_web(q: str, **_) -> list[dict]:
    res = monid().search(q, purpose="research")
    return [{"tool": "web", "title": s.get("title") or s["url"], "url": s["url"], "snippet": s.get("snippet") or ""}
            for s in res.get("sources", [])[:6]]


def t_wikipedia(q: str, **_) -> list[dict]:
    p = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": q, "srlimit": 3, "format": "json"})
    hits = json.loads(http_get("https://en.wikipedia.org/w/api.php?" + p))["query"]["search"]
    return [{"tool": "wikipedia", "title": h["title"], "snippet": _strip(h.get("snippet", "")),
             "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(h["title"].replace(" ", "_"))} for h in hits]


def _abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def t_openalex(q: str, **_) -> list[dict]:
    p = urllib.parse.urlencode({"search": q, "per-page": 5, "filter": "has_abstract:true",
                                "select": "id,doi,title,publication_year,cited_by_count,abstract_inverted_index"})
    out = []
    for w in json.loads(http_get("https://api.openalex.org/works?" + p))["results"]:
        text = _abstract(w.get("abstract_inverted_index"))
        out.append({"tool": "openalex", "title": f"{w.get('title')} ({w.get('publication_year')}, cited {w.get('cited_by_count')})",
                    "url": w.get("doi") or w["id"], "snippet": text[:300],
                    "doc": {"text": f"{w.get('title')}. Abstract: {text}", "label": "abstract only"}})
    return out


WB = {}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2}


def t_worldbank(q: str, countries=None, **_) -> list[dict]:
    if not WB:
        rows = json.loads(http_get("https://api.worldbank.org/v2/indicator?format=json&per_page=30000&source=2", 60))[1]
        WB.update({r["id"]: r["name"] for r in rows})
    want = _words(q)
    best = sorted(WB.items(), key=lambda kv: -len(want & _words(kv[1])))[:2]
    codes = ";".join(c for c in (countries or []) if re.fullmatch(r"[A-Za-z]{3}", c)) or "WLD"
    out = []
    for ind, name in best:
        if not want & _words(name):
            continue
        url = f"https://api.worldbank.org/v2/country/{codes}/indicator/{ind}?format=json&per_page=400&date=1990:2025"
        try:
            data = json.loads(http_get(url))
            lines = [f"{d['country']['value']} | {d['date']} | {d['value']}" for d in data[1] if d.get("value") is not None]
        except Exception:  # noqa: BLE001
            continue
        if lines:
            out.append({"tool": "worldbank", "title": f"World Bank: {name} ({codes})", "url": url,
                        "snippet": "; ".join(lines[:3]),
                        "doc": {"text": f"World Bank indicator {ind}: {name}\ncountry | year | value\n" + "\n".join(lines)}})
    return out


OWID: list[str] = []


def t_owid(q: str, countries=None, **_) -> list[dict]:
    if not OWID:
        xml = http_get("https://ourworldindata.org/sitemap.xml", 60).decode("utf-8", "ignore")
        OWID.extend(re.findall(r"https://ourworldindata\.org/grapher/([a-z0-9-]+)", xml))
    want = _words(q)
    best = sorted(OWID, key=lambda s: -len(want & set(s.split("-"))))[:2]
    out = []
    for slug in best:
        if not want & set(slug.split("-")):
            continue
        url = f"https://ourworldindata.org/grapher/{slug}.csv"
        try:
            rows = list(csv.reader(io.StringIO(http_get(url).decode("utf-8", "ignore"))))
        except Exception:  # noqa: BLE001
            continue
        head, body = rows[0], rows[1:]
        names = [c.lower() for c in (countries or [])]
        if names:
            body = [r for r in body if r and r[0].lower() in names] or body
        body = body[-300:]
        out.append({"tool": "owid", "title": f"OWID: {slug}", "url": url, "snippet": " | ".join(head),
                    "doc": {"text": " | ".join(head) + "\n" + "\n".join(" | ".join(r) for r in body)}})
    return out


TOOLS = {"web": t_web, "wikipedia": t_wikipedia, "openalex": t_openalex, "worldbank": t_worldbank, "owid": t_owid}
CAPS = {"web": 5, "wikipedia": 3, "openalex": 3, "worldbank": 2, "owid": 2}


def fetch(results: list[dict]) -> list[dict]:
    docs, via_monid = [], []
    for r in results:
        if r.get("doc"):
            docs.append({**r, "text": r["doc"]["text"], "label": r["doc"].get("label", "data")})
        elif trusted(r["url"]):
            page = _direct(r["url"])
            if page:
                docs.append({**r, "text": page["text"], "label": "page"})
            else:
                via_monid.append(r)
        elif public_url(r["url"]):
            via_monid.append(r)
    for i in range(0, len(via_monid), 3):
        batch = via_monid[i:i + 3]
        try:
            got = monid().fetch([b["url"] for b in batch], prose=True)
        except Exception:  # noqa: BLE001
            continue
        by_url = {d["url"]: d for d in got.get("documents", [])}
        for b in batch:
            d = by_url.get(b["url"])
            text = _strip(d.get("text") or "") if d else ""
            if len(text) > 300:
                docs.append({**b, "text": text, "label": "page"})
    return docs


def passages(text: str, terms: set[str], limit: int = 14000) -> str:
    """The parts of a long page that mention the claim's words, in page order."""
    if len(text) <= limit:
        return text
    paras = [p for p in re.split(r"\n+", text) if p.strip()]
    scored = sorted(range(len(paras)), key=lambda i: -len(terms & _words(paras[i])))
    keep, size = set(), 0
    for i in scored:
        if size > limit:
            break
        keep.add(i)
        size += len(paras[i])
    return "\n".join(paras[i] for i in sorted(keep))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%.]+", " ", s.lower()).strip()


# ------------------------------------------------------------------ run

def understand(question: str) -> dict:
    """Step 0: Breakpoint's own interpret step, unchanged, on the live model (Qwen) as in production."""
    import os
    os.environ.update({"LLM_BASE_URL": BASE, "LLM_API_KEY": (CFG / "llm.key").read_text().strip(),
                       "LLM_MODEL": "qwen/qwen3.8-27b", "LLM_DISABLE_THINKING": "1"})
    from brain.interpret import interpret
    from llm.client import Client
    item = interpret(Client(), question).model_dump(mode="json")
    keep = ("restatement", "category", "measure", "unit", "entities", "time", "comparison", "shape", "need", "facts", "topic")
    return {k: item.get(k) for k in keep}


def playbook(category: str) -> str:
    f = Path(__file__).resolve().parents[1] / "discovery" / "playbook" / f"{category}.yaml"
    return (f if f.exists() else f.with_name("_generic.yaml")).read_text()[:4000]


def dig(model: str, claim: str, reading: dict | None = None) -> dict:
    t0 = time.monotonic()
    log = {"claim": claim, "model": model, "errors": [], "reading": reading}
    try:
        ask = {"claim": claim}
        if reading:
            ask = {"claim": claim, "breakpoint_reading": reading,
                   "area_playbook (where this area's data usually lives)": playbook(reading.get("category") or "_generic")}
        plan = chat(model, NEEDS, ask)
    except Exception as exc:  # noqa: BLE001
        log["errors"].append(str(exc))
        return log
    needs = plan.get("needs") or []
    log["mode"], log["needs"] = plan.get("mode"), needs
    routes, used = [], {k: 0 for k in TOOLS}
    for n in needs:
        for r in n.get("routes") or []:
            tool = r.get("tool")
            if tool in TOOLS and used[tool] < CAPS[tool] and r.get("query"):
                used[tool] += 1
                routes.append(r)
    log["routes"] = routes

    def run(r):
        try:
            return TOOLS[r["tool"]](r["query"], countries=r.get("countries"))
        except Exception as exc:  # noqa: BLE001
            log["errors"].append(f"{r['tool']}: {type(exc).__name__}: {str(exc)[:120]}")
            return []
    with ThreadPoolExecutor(6) as pool:
        found = [x for xs in pool.map(run, routes) for x in xs]
    seen, results = set(), []
    for f in found:
        if f["url"] not in seen:
            seen.add(f["url"])
            results.append(f)
    log["results"] = [{k: f[k] for k in ("tool", "title", "url")} for f in results]
    if not results:
        log["seconds"] = round(time.monotonic() - t0, 1)
        return log
    try:
        pick = chat(model, PICK, {"claim": claim, "needs": [n.get("evidence") for n in needs],
                                  "results": [{"n": i, "tool": f["tool"], "title": f["title"], "url": f["url"],
                                               "snippet": f["snippet"][:240]} for i, f in enumerate(results)]}, 400)
        chosen = [results[i] for i in pick.get("open", []) if isinstance(i, int) and 0 <= i < len(results)][:8]
    except Exception as exc:  # noqa: BLE001
        log["errors"].append(str(exc))
        chosen = results[:6]
    docs = fetch(chosen)
    log["opened"] = [d["url"] for d in chosen]
    log["fetched"] = [d["url"] for d in docs]
    terms = _words(claim + " " + " ".join(str(n.get("evidence")) for n in needs))

    def read(d):
        text = passages(d["text"], terms)
        try:
            out = chat(model, READ, {"claim": claim, "needs": [n.get("evidence") for n in needs],
                                     "page": {"title": d["title"], "url": d["url"], "kind": d["label"], "text": text}})
        except Exception as exc:  # noqa: BLE001
            log["errors"].append(str(exc))
            return []
        recs = []
        page = _norm(d["text"])
        for r in out.get("records") or []:
            if not isinstance(r, dict):
                continue
            quote = _norm(str(r.get("supporting_passage") or ""))
            r["verified"] = len(quote) >= 20 and quote in page
            r["source_url"], r["source_title"], r["source_type"] = d["url"], d["title"], d["tool"] + ":" + d["label"]
            recs.append(r)
        return recs
    with ThreadPoolExecutor(4) as pool:
        records = [r for rs in pool.map(read, docs) for r in rs]
    log["records"] = records
    log["seconds"] = round(time.monotonic() - t0, 1)
    return log


def summary(log: dict) -> dict:
    recs = log.get("records") or []
    ok = [r for r in recs if r.get("verified")]
    return {"claim": log["claim"][:60], "needs": len(log.get("needs") or []), "routes": len(log.get("routes") or []),
            "results": len(log.get("results") or []), "fetched": len(log.get("fetched") or []),
            "records": len(recs), "verified": len(ok), "unverified": len(recs) - len(ok),
            "sources": len({r["source_url"] for r in ok}),
            "high": sum(r.get("relevance") == "high" for r in ok),
            "with_values": sum(bool(r.get("values")) for r in ok),
            "supports": sum(r.get("supports_or_contradicts") == "supports" for r in ok),
            "contradicts": sum(r.get("supports_or_contradicts") == "contradicts" for r in ok),
            "seconds": log.get("seconds"), "errors": len(log["errors"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--claims", type=int, default=len(CLAIMS))
    ap.add_argument("--question", help="one question, run through Breakpoint's interpret first")
    ap.add_argument("--reading", help="reuse a saved interpretation (JSON file) so both models get the same one")
    a = ap.parse_args()
    logs = []
    if a.question:
        reading = json.loads(Path(a.reading).read_text()) if a.reading else understand(a.question)
        print("BREAKPOINT READING:", json.dumps(reading, ensure_ascii=False), flush=True)
        log = dig(a.model, a.question, reading)
        print(json.dumps(summary(log)), flush=True)
        Path(a.out).write_text(json.dumps([log], indent=1, ensure_ascii=False))
        return
    for claim in CLAIMS[:a.claims]:
        log = dig(a.model, claim)
        logs.append(log)
        print(json.dumps(summary(log)), flush=True)
        Path(a.out).write_text(json.dumps(logs, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
