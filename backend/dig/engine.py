"""The dig: pull everything pertinent to a claim from the internet. It never answers the claim.

Owner's design ("as-pertinent"):
  Breakpoint interprets the message -> the dig model asks "what does this need?" -> it fetches anything
  relevant from all pipelines -> the evidence goes back to the brain, which builds the table and answers.

Per question:
  1 NEEDS   every piece of evidence that would confirm or break the claim (direct measures first,
            then honest proxies), and which areas of life hold it.
  2 PLAN    per need: the field's own vocabulary, the organisations that collect it, and searches.
            The registry's named sources are hints; the model may go to any producer it knows.
  3 ROUND   search -> pick what to open -> open (with fallbacks, every failure has a reason)
            -> read into evidence records (kept only when the quote is on the page) and leads.
  4 ASSESS  which needs are resolved, partly resolved or missing; follow leads and new terms for the
            gaps only. Up to 3 rounds.
Success is measured by needs resolved, not by results collected.
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait

from . import llm, sources, tools

TOOLS_HELP = (
    "Tools: google (Google web search; best for reports, official releases, industry research, articles, PDFs; "
    "use the field's own terms; target a producer with 'site:domain' or its name), "
    "openalex (scholarly papers; query the measured variable and study design), "
    "wikipedia (orientation and its cited sources only), "
    "worldbank (World Bank indicator in plain words, countries as ISO3 codes), "
    "owid (Our World in Data chart topic in plain words, optional country names), "
    "fred (an exact FRED series id only if you know it).")

NEEDS = (
    "You plan evidence for a claim checker. Do NOT answer the claim. Ask: what does this need? "
    "breakpoint_reading is how Breakpoint understood the question; keep its meaning but do not narrow it: "
    "if the person's words allow several fair ways to test the claim (behaviour, stated preference, "
    "availability, consumption, outcomes), include each. List every piece of evidence that would confirm "
    "OR break the claim: first the direct measures, then honest proxies, each with what result would "
    "break the claim. Resolve geography and period from the claim; if none is named, say what default "
    "is reasonable and also allow other places. Choose the areas of life (ids from 'areas') where this "
    "evidence usually lives; any number. JSON: {\"mode\": \"numbers\"|\"findings\", \"areas\": [ids], "
    "\"needs\": [{\"evidence\": str, \"directness\": \"direct\"|\"proxy\", \"would_break_if\": str, "
    "\"where\": str, \"when\": str}]}. 3 to 7 needs.")

PLAN = (
    "For each evidence need, plan the search like a specialist researcher in that field. "
    "specialist_terms: how professionals in that field name and measure this (their vocabulary, metric "
    "names, survey or dataset names), not the person's everyday words. producers: the organisations that "
    "actually collect or publish this evidence (statistics offices, agencies, trade bodies, market "
    "researchers, pollsters, leagues, journals, companies); use 'source_hints' where they fit and add any "
    "other producer you know; for a country, include that country's own official statistics body. "
    "searches: 2 to 4 per need, each different, each aimed at that need (never a rewording of the whole "
    "claim): combine specialist terms with a producer, place and period. " + TOOLS_HELP +
    " JSON: {\"plan\": [{\"need\": int, \"specialist_terms\": [str], \"producers\": [str], "
    "\"searches\": [{\"tool\": str, \"query\": str, \"countries\": [str]}]}]}.")

PICK = (
    "Choose which search results to open. You see the evidence needs (with status) and numbered results, "
    "each tagged with the need its search served. Pick up to {n} results most likely to contain the needed "
    "figures or findings: original producers, specific reports, datasets, studies and data-led articles; "
    "cover every unresolved need and both sides of the claim. Skip shops, login walls, social posts, "
    "video pages and pages that only repeat the question. JSON: {\"open\": [{\"n\": int, \"need\": int}]}.")

READ = (
    "Read this page and write evidence records for the claim's needs. Use ONLY this page. Each record: "
    "need (index), finding (one plain sentence), supporting_passage (an exact contiguous copy of 1-3 "
    "sentences or one table row from the page, character for character), measured_variable, values "
    "(numbers as written, or []), units, sample_size, methodology, conditions (place, period, "
    "population), limitations, relevance (high = directly measures the need; medium = close proxy; "
    "low = background), supports_or_contradicts (supports|contradicts|mixed|null). Unknown = null. Never "
    "use outside knowledge or invent numbers. Also list leads: named reports, surveys, datasets, tables or "
    "organisations this page cites that would hold better evidence for a need, each with a search query "
    "to find it. Never write a record that only says the page lacks something. JSON: {\"records\": [...] (at most 8), \"leads\": [{\"need\": int, \"name\": str, "
    "\"query\": str}] (at most 4)}. If nothing is pertinent return empty lists.")

ASSESS = (
    "You track research progress. For each evidence need, judge from the verified findings: resolved "
    "(a direct, credible measure in hand), partial (only proxies, wrong place/period, or one weak "
    "source) or missing. A topically related result that does not measure the need does not count. "
    "For every need that is not resolved, write the next searches: follow the leads (named reports, "
    "surveys, datasets, organisations), switch to the field's own vocabulary, try other producers, "
    "places or formats (PDF reports, data tables). Never repeat a query in 'tried'. " + TOOLS_HELP +
    " JSON: {\"needs\": [{\"need\": int, \"status\": \"resolved\"|\"partial\"|\"missing\", \"gap\": str}], "
    "\"next\": [{\"need\": int, \"tool\": str, \"query\": str, \"countries\": [str]}]} (next: at most 10).")


def _int(v):
    """Need numbers as the model wrote them ("2", 2, "need 2") -> int, else None."""
    if isinstance(v, int):
        return v
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%.]+", " ", str(s).lower()).strip()


def _passages(text: str, terms: set[str], limit: int = 15000) -> str:
    """The parts of a long page that mention the needs' words, in page order (tables kept whole-row)."""
    if len(text) <= limit:
        return text
    paras = [p for p in re.split(r"\n+", text) if p.strip()]
    scored = sorted(range(len(paras)), key=lambda i: -(len(terms & tools._words(paras[i])) + (1 if re.search(r"\d", paras[i]) else 0)))
    keep, size = set(), 0
    for i in scored:
        if size > limit:
            break
        keep.add(i)
        size += len(paras[i]) + 1
    return "\n".join(paras[i] for i in sorted(keep))


class Dig:
    def __init__(self, claim: str, reading: dict | None = None, *, budget_usd: float = 0.02,
                 deadline_s: float = 150, rounds: int = 3):
        self.claim, self.reading = claim, reading or {}
        self.budget = tools.Budget(budget_usd)
        self.end = time.monotonic() + deadline_s
        self.max_rounds = rounds
        self.t0 = time.monotonic()
        self.needs: list[dict] = []
        self.plan: list[dict] = []
        self.areas: list[str] = []
        self.mode = "findings"
        self.searches: list[dict] = []
        self.pages: list[dict] = []          # every URL we tried to open, with outcome
        self.records: list[dict] = []
        self.dropped = 0                      # records whose quote was not on the page
        self.leads: list[dict] = []
        self.results: dict[str, dict] = {}    # url -> result (deduped across rounds)
        self.opened: set[str] = set()
        self.errors: list[str] = []
        self.rounds_run = 0
        self.lock = threading.Lock()          # late searches land from background threads
        self.docs: list[dict] = []            # pages read, kept for the brain's own table reading
        self.timings: dict[str, float] = {}

    # -------------------------------------------------------------- steps
    def _time_left(self) -> float:
        return self.end - time.monotonic()

    def think_needs(self) -> None:
        out = llm.ask(NEEDS, {"claim": self.claim, "breakpoint_reading": self.reading, "areas": sources.index()})
        self.mode = out.get("mode") if out.get("mode") in ("numbers", "findings") else "findings"
        self.areas = [a for a in out.get("areas") or [] if isinstance(a, str)][:8]
        self.needs = [{"id": i, **{k: n.get(k) for k in ("evidence", "directness", "would_break_if", "where", "when")},
                       "status": "missing", "gap": ""} for i, n in enumerate((out.get("needs") or [])[:7]) if isinstance(n, dict)]

    def think_plan(self) -> list[dict]:
        out = llm.ask(PLAN, {"claim": self.claim, "needs": self._needs_view(), "source_hints": sources.hints(self.areas),
                             "rules": sources.rules()}, max_tokens=3500)
        self.plan = [{**p, "need": _int(p.get("need"))} for p in out.get("plan") or [] if isinstance(p, dict)]
        queue = []
        for p in self.plan:
            for s in (p.get("searches") or [])[:4]:
                if isinstance(s, dict):
                    queue.append({**s, "need": p["need"]})
        return queue

    def _needs_view(self) -> list[dict]:
        return [{"need": n["id"], "evidence": n["evidence"], "directness": n["directness"],
                 "would_break_if": n["would_break_if"], "where": n["where"], "when": n["when"],
                 "status": n["status"], "gap": n["gap"]} for n in self.needs]

    def run_searches(self, queue: list[dict], round_no: int, cap: int = 16, wait_s: float = 12.0) -> None:
        tried = {(s["tool"], s["query"].lower()) for s in self.searches}
        todo = []
        for s in queue:
            tool, q = str(s.get("tool") or "google"), str(s.get("query") or "").strip()
            if not q or (tool, q.lower()) in tried or tool not in tools.SEARCH:
                continue
            tried.add((tool, q.lower()))
            todo.append({"round": round_no, "tool": tool, "query": q[:300], "need": s.get("need"),
                         "countries": s.get("countries") or []})
            if len(todo) >= cap:
                break

        def one(s):
            found, err = tools.search(s["tool"], s["query"], self.budget, s["countries"])
            return s, found, err
        pool = ThreadPoolExecutor(12)

        def land(s, found, err):
            with self.lock:
                s.update({"results": len(found), "error": err})
                for f in found:
                    if f.get("url") and f["url"] not in self.results:
                        self.results[f["url"]] = {**f, "need": s["need"], "query": s["query"]}
        try:
            jobs = [pool.submit(one, s) for s in todo]
            # Wait for most searches, not the slowest: a late search still lands and is used next round.
            done, _ = wait(jobs, timeout=max(4.0, min(12.0, wait_s)))
        finally:
            pool.shutdown(wait=False, cancel_futures=False)
        for s, j in zip(todo, jobs):
            self.searches.append(s)
            if j in done:
                land(*j.result())
            else:
                s.update({"results": 0, "error": "still running"})
                j.add_done_callback(lambda f: f.exception() is None and land(*f.result()))

    def pick(self, n: int) -> list[dict]:
        with self.lock:
            fresh = [r for u, r in self.results.items() if u not in self.opened]
        if not fresh:
            return []
        shown = fresh[:70]
        try:
            out = llm.ask(PICK.replace("{n}", str(n)), {
                "claim": self.claim, "needs": self._needs_view(),
                "results": [{"n": i, "need": r.get("need"), "tool": r["tool"], "title": str(r["title"])[:160],
                             "url": r["url"], "snippet": str(r.get("snippet") or "")[:220]} for i, r in enumerate(shown)]}, 800)
            chosen = []
            for c in out.get("open") or []:
                i = _int(c.get("n") if isinstance(c, dict) else c)
                if isinstance(i, int) and 0 <= i < len(shown) and shown[i] not in chosen:
                    if isinstance(c, dict) and _int(c.get("need")) is not None:
                        shown[i] = {**shown[i], "need": _int(c["need"])}
                    chosen.append(shown[i])
            return chosen[:n] or shown[:n]
        except llm.DigModelError as exc:
            self.errors.append(f"pick: {exc}")
            return shown[:n]

    def open_and_read(self, chosen: list[dict], round_no: int, until: float) -> None:
        for r in chosen:
            self.opened.add(r["url"])
        terms = tools._words(self.claim + " " + " ".join(str(n["evidence"]) for n in self.needs) + " " +
                             " ".join(" ".join(p.get("specialist_terms") or []) for p in self.plan))

        def one(r):
            doc, tried = tools.fetch(r, self.budget)
            page = {"round": round_no, "url": r["url"], "title": str(r.get("title"))[:200], "tool": r["tool"],
                    "need": r.get("need"), "outcome": "read" if doc else "could not open", "attempts": tried}
            if not doc:
                return page, [], []
            try:
                out = llm.ask(READ, {"claim": self.claim, "needs": self._needs_view(),
                                     "page": {"title": doc.get("title"), "url": doc["url"], "kind": doc.get("kind"),
                                              "text": _passages(doc["text"], terms)}}, 3500)
            except llm.DigModelError as exc:
                page["outcome"] = f"opened, reading failed ({exc})"
                return page, [], []
            body = _norm(doc["text"])
            self.docs.append({"url": doc["url"], "title": doc.get("title") or doc["url"], "text": doc["text"][:150000],
                              "tables": doc.get("tables") or [], "kind": doc.get("kind")})
            kept, lost = [], 0
            for rec in out.get("records") or []:
                if not isinstance(rec, dict):
                    continue
                quote = _norm(rec.get("supporting_passage") or "")
                if len(quote) < 20 or quote not in body:
                    lost += 1
                    continue
                if rec.get("relevance") == "low" and not rec.get("supports_or_contradicts") and not rec.get("values"):
                    continue    # background with no figure and no bearing on the claim
                kept.append({**rec, "need": _int(rec.get("need")), "source_url": doc["url"], "source_title": doc.get("title"),
                             "source_type": f"{r['tool']}:{doc.get('kind')}", "round": round_no})
            page.update({"records": len(kept), "dropped": lost})
            leads = [{**l, "need": _int(l.get("need")), "from": doc["url"]} for l in (out.get("leads") or []) if isinstance(l, dict) and l.get("query")]
            return page, kept, leads
        pool = ThreadPoolExecutor(12)
        try:
            jobs = [pool.submit(one, r) for r in chosen]
            done, _ = wait(jobs, timeout=max(5, until - time.monotonic()))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        for r, j in zip(chosen, jobs):
            if j not in done:
                self.pages.append({"round": round_no, "url": r["url"], "title": str(r.get("title"))[:200], "tool": r["tool"],
                                   "need": r.get("need"), "outcome": "out of time", "attempts": []})
                continue
            try:
                page, kept, leads = j.result()
            except Exception as exc:  # noqa: BLE001
                self.errors.append(f"read: {type(exc).__name__}")
                continue
            self.pages.append(page)
            self.records += kept
            self.dropped += page.get("dropped", 0)
            self.leads += leads

    def assess(self) -> list[dict]:
        digest = []
        for n in self.needs:
            recs = [r for r in self.records if r.get("need") == n["id"]]
            recs.sort(key=lambda r: {"high": 0, "medium": 1}.get(r.get("relevance"), 2))
            digest.append({"need": n["id"], "evidence": n["evidence"],
                           "findings": [f"[{r.get('relevance')}] {r.get('finding')} ({r.get('source_title') or r['source_url']})" for r in recs[:6]]})
        try:
            out = llm.ask(ASSESS, {"claim": self.claim, "needs": digest, "leads": self.leads[-16:],
                                   "plan": [{"need": p.get("need"), "terms": p.get("specialist_terms"), "producers": p.get("producers")} for p in self.plan],
                                   "tried": [f"{s['tool']}: {s['query']}" for s in self.searches]}, 2500)
        except llm.DigModelError as exc:
            self.errors.append(f"assess: {exc}")
            return []
        for a in out.get("needs") or []:
            if isinstance(a, dict) and _int(a.get("need")) is not None:
                for n in self.needs:
                    if n["id"] == _int(a["need"]) and a.get("status") in ("resolved", "partial", "missing"):
                        n["status"], n["gap"] = a["status"], str(a.get("gap") or "")[:300]
        return [{**s, "need": _int(s.get("need"))} for s in out.get("next") or [] if isinstance(s, dict)]

    # -------------------------------------------------------------- run
    def _tick(self, name: str, since: float) -> float:
        now = time.monotonic()
        self.timings[name] = round(self.timings.get(name, 0) + now - since, 1)
        return now

    def run(self) -> dict:
        t = time.monotonic()
        try:
            self.think_needs()
            t = self._tick("needs", t)
            queue = self.think_plan()
            t = self._tick("plan", t)
        except llm.DigModelError as exc:
            self.errors.append(f"planning: {exc}")
            return self.result()
        # Share what is left between the rounds so every round gets its turn (about 45% / 30% / 25%),
        # keeping ~12 s per round for judging what is still missing.
        left = max(30.0, self._time_left())
        shares = {1: 0.45, 2: 0.75, 3: 1.0}
        start = time.monotonic()
        for round_no in range(1, self.max_rounds + 1):
            box_end = start + left * shares.get(round_no, 1.0) - (0 if round_no == self.max_rounds else 12)
            if box_end - time.monotonic() < 15:
                break
            self.rounds_run = round_no
            self.run_searches(queue, round_no, cap=18 if round_no == 1 else 10,
                              wait_s=0.3 * (box_end - time.monotonic()))
            t = self._tick(f"r{round_no}_search", t)
            chosen = self.pick(16 if round_no == 1 else 10)
            t = self._tick(f"r{round_no}_pick", t)
            self.open_and_read(chosen, round_no, until=box_end - (12 if round_no == self.max_rounds else 0))
            t = self._tick(f"r{round_no}_open_read", t)
            queue = self.assess()
            t = self._tick(f"r{round_no}_assess", t)
            if round_no == self.max_rounds or not queue or all(n["status"] == "resolved" for n in self.needs):
                break
        return self.result()

    def result(self) -> dict:
        status = {s: sum(n["status"] == s for n in self.needs) for s in ("resolved", "partial", "missing")}
        return {
            "claim": self.claim, "reading": self.reading, "model": llm.model_name(), "mode": self.mode,
            "areas": self.areas, "needs": self.needs, "plan": self.plan,
            "records": self.records, "leads": self.leads, "searches": self.searches, "pages": self.pages,
            "summary": {"needs": len(self.needs), **status, "records": len(self.records),
                        "records_dropped_quote_not_on_page": self.dropped,
                        "sources": len({r["source_url"] for r in self.records}),
                        "searches": len(self.searches), "pages_tried": len(self.pages),
                        "pages_read": sum(p["outcome"] == "read" for p in self.pages),
                        "rounds": self.rounds_run, "paid_usd": round(self.budget.spent, 5),
                        "seconds": round(time.monotonic() - self.t0, 1), "timings": self.timings},
            "docs": self.docs,
            "errors": self.errors,
        }


def dig(claim: str, reading: dict | None = None, **kw) -> dict:
    """Everything pertinent to the claim, as evidence records. Never an answer."""
    return Dig(claim, reading, **kw).run()
