"""The dig: pull everything pertinent to a claim from the internet. It never answers the claim.

Owner's design ("as-pertinent"):
  Breakpoint interprets the message -> the dig model asks "what does this need?" -> it fetches anything
  relevant from all pipelines -> the evidence goes back to the brain, which builds the table and answers.

Per question, an orchestrator runs these at the same time:
  NEEDS        every piece of evidence that would confirm or break the claim.
  one WORKER   per need: plans its own expert searches, opens pages, reads them into evidence records
               (kept only when the quote is on the page), judges the gap and searches again.
  DATA worker  whole datasets (all countries, all years) for the claim's measures and their companions.
Workers claim every query and page first, so nothing is searched or opened twice.
Success is measured by needs resolved, not by results collected.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed, TracedPool as ThreadPoolExecutor
import math
import re
import threading
import time
from concurrent.futures import wait

from . import data, llm, sources, tools

TOOLS_HELP = (
    "Tools: web (best for reports, official releases, industry research, articles, PDFs; 3 to 8 keywords in the "
    "field's own terms; target a producer by name or with 'site:domain'), "
    "openalex (scholarly papers; query the measured variable and study design), "
    "wikipedia (orientation and its cited sources only). A colleague already loads whole World Bank and "
    "Our World in Data datasets, so do not search for those.")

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
    "\"where\": str, \"when\": str}]}. 2 to 4 needs: put measures that the same sources would report "
    "together into one need.")

PLAN = (
    "You are one researcher in a team; each member owns ONE evidence need. Yours is 'need'; 'others' belong to "
    "colleagues, so do not search for those. Plan like a specialist in that field. terms: how professionals name "
    "and measure this (metric, survey or dataset names), not everyday words. producers: who actually collects it "
    "(statistics offices, agencies, trade bodies, market researchers, pollsters, leagues, journals); use "
    "'source_hints' where they fit and any other you know; for a country include its own statistics body. "
    "searches: 3 different ones combining terms with a producer, place and period; prefer pages that hold a TABLE "
    "of figures. " + TOOLS_HELP + " JSON: {\"terms\": [str], \"producers\": [str], \"searches\": "
    "[{\"tool\": str, \"query\": str, \"countries\": [str]}]}.")

PICK = (
    "Choose which search results to open for your evidence need. Pick up to {n} results most likely to contain the needed "
    "figures or findings: original producers, specific reports, datasets, studies and data-led articles; "
    "pages with data tables first; cover both sides of the claim. Skip shops, login walls, social posts, "
    "video pages and pages that only repeat the question. JSON: {\"open\": [result numbers]}.")

READ = (
    "Read this page and write evidence records for the claim's needs. Use ONLY this page. Each record: "
    "need (index), finding (one plain sentence), supporting_passage (an exact contiguous copy of 1-3 "
    "sentences or one table row from the page, character for character), measured_variable, values "
    "(numbers as written, or []), units, sample_size, methodology, conditions (place, period, "
    "population), limitations, relevance (high = directly measures the need; medium = close proxy; "
    "low = background), supports_or_contradicts (supports|contradicts|mixed|null). Unknown = null. Never "
    "use outside knowledge or invent numbers. Also list leads: named reports, surveys, datasets, tables or "
    "organisations this page cites that would hold better evidence for a need, each with a search query "
    "to find it. Never write a record that only says the page lacks something. JSON: {\"records\": [...] (at most 5), \"leads\": [{\"need\": int, \"name\": str, "
    "\"query\": str}] (at most 2)}. If nothing is pertinent return empty lists.")

ASSESS = (
    "You judge one evidence need from the verified findings: resolved (a direct, credible measure in hand), "
    "partial (only proxies, wrong place or period, or one weak source) or missing. A topically related result "
    "that does not measure the need does not count. If it is not resolved, write up to 3 next searches: follow "
    "the leads (named reports, surveys, datasets), change vocabulary, producer or format. Never repeat a query "
    "in 'tried'. " + TOOLS_HELP + " JSON: {\"status\": \"resolved\"|\"partial\"|\"missing\", \"gap\": str, "
    "\"next\": [{\"tool\": str, \"query\": str, \"countries\": [str]}]}.")


def _int(v):
    """Need numbers as the model wrote them ("2", 2, "need 2") -> int, else None."""
    if isinstance(v, int):
        return v
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%.]+", " ", unescape_numbers(str(s)).lower()).strip()


def _passages(text: str, terms: set[str], limit: int = 9000) -> str:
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
    """The orchestrator. One worker per evidence need, plus a data worker, all running at the same time.
    Workers claim queries and pages here first, so no two of them search or open the same thing."""

    def __init__(self, claim: str, reading: dict | None = None, *, budget_usd: float = 0.02,
                 deadline_s: float = 75, rounds: int = 3):
        self.claim, self.reading = claim, reading or {}
        self.budget = tools.Budget(budget_usd)
        self.t0 = time.monotonic()
        self.end = self.t0 + deadline_s
        self.max_rounds = rounds
        self.needs: list[dict] = []
        self.plan: list[dict] = []
        self.areas: list[str] = []
        self.mode = "findings"
        self.searches: list[dict] = []
        self.pages: list[dict] = []           # every page we tried to open, with outcome
        self.records: list[dict] = []
        self.dropped = 0                      # records whose quote was not on the page
        self.leads: list[dict] = []
        self.docs: list[dict] = []            # pages read, with their tables, for the brain
        self.datasets: list[dict] = []        # whole datasets as rows
        self.data_note = ""
        self.errors: list[str] = []
        self.rounds_run = 0
        self.timings: dict[str, float] = {}
        self.lock = threading.Lock()
        self.claimed_pages: set[str] = set()
        self.claimed_queries: set[tuple] = set()
        self.closed = False                   # after the deadline, late workers change nothing

    def _left(self) -> float:
        return self.end - time.monotonic()

    def _mark(self, name: str) -> None:
        self.timings[name] = round(time.monotonic() - self.t0, 1)

    def _claim(self, pool: set, key) -> bool:
        with self.lock:
            if self.closed or key in pool:
                return False
            pool.add(key)
            return True

    @timed("needs")
    def think_needs(self) -> None:
        out = llm.ask(NEEDS, {"claim": self.claim, "breakpoint_reading": self.reading, "areas": sources.index()}, 1800, 30)
        self.mode = out.get("mode") if out.get("mode") in ("numbers", "findings") else "findings"
        self.areas = [a for a in out.get("areas") or [] if isinstance(a, str)][:8]
        self.needs = [{"id": i, **{k: n.get(k) for k in ("evidence", "directness", "would_break_if", "where", "when")},
                       "status": "missing", "gap": ""} for i, n in enumerate([n for n in out.get("needs") or [] if isinstance(n, dict)][:4])]

    # ---------------------------------------------------------- one worker
    @timed("worker")
    def worker(self, need: dict) -> None:
        mine = {k: need[k] for k in ("evidence", "directness", "would_break_if", "where", "when")}
        try:
            out = llm.ask(PLAN, {"claim": self.claim, "need": mine, "others": [n["evidence"] for n in self.needs if n is not need],
                                 "source_hints": sources.hints(self.areas, 45)}, 900, 25)
        except llm.DigModelError as exc:              # no plan: search for the evidence in its own words
            self.errors.append(f"plan {need['id']}: {exc}")
            out = {"searches": [{"tool": "web", "query": str(need["evidence"])[:200]}]}
        plan = {"need": need["id"], "specialist_terms": [str(t) for t in out.get("terms") or []],
                "producers": [str(p) for p in out.get("producers") or []]}
        with self.lock:
            self.plan.append(plan)
        self._mark(f"w{need['id']} plan")
        terms = tools._words(" ".join([self.claim, str(need["evidence"]), *plan["specialist_terms"]]))
        queue, seen = out.get("searches") or [], {}
        for round_no in range(1, self.max_rounds + 1):
            if self._left() < 14 or self.closed:
                return
            self.rounds_run = max(self.rounds_run, round_no)
            at = f"w{need['id']} r{round_no}"
            self._search(queue, need, round_no, seen)
            self._mark(at + " search")
            chosen = self._pick(need, mine, seen, min(5, self._pages_each() + 1) if round_no == 1 else 4)
            self._mark(at + " pick")
            self._read(chosen, need, mine, terms, round_no)
            self._mark(at + " read")
            if self._left() < 6 or self.closed:
                return
            queue = self._assess(need, mine)
            if not queue or need["status"] == "resolved":
                return

    @timed("search")
    def _search(self, queue: list, need: dict, round_no: int, seen: dict) -> None:
        todo = []
        for s in queue[:4]:
            if not isinstance(s, dict):
                continue
            tool, q = str(s.get("tool") or "web"), str(s.get("query") or "").strip()[:300]
            tool = "web" if tool == "google" else tool
            if q and tool in ("web", "openalex", "wikipedia") and self._claim(self.claimed_queries, (tool, frozenset(tools._words(q)) or q)):
                todo.append({"round": round_no, "tool": tool, "query": q, "need": need["id"],
                             "countries": s.get("countries") or [], "results": 0, "error": "out of time"})
        if not todo:
            return
        pool = ThreadPoolExecutor(len(todo))
        try:
            web = [s for s in todo if s["tool"] == "web"]
            jobs = {pool.submit(tools.search, s["tool"], s["query"], self.budget, s["countries"]): [s] for s in todo if s["tool"] != "web"}
            for batch in (web[:3], web[3:]):                  # three web queries travel in one call
                if batch:
                    jobs[pool.submit(tools.search_web, [s["query"] for s in batch], str(need["evidence"]), self.budget)] = batch
            done, _ = wait(jobs, timeout=max(3, min(12, self._left() - 8)))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        for j in done:
            found, err = j.result()
            for s in jobs[j]:
                s.update(results=len(found), error=err)
            for f in found:
                if f.get("url"):
                    seen.setdefault(tools.page_key(f["url"]), f)
        with self.lock:
            if not self.closed:
                self.searches += todo

    @timed("pick")
    def _pick(self, need: dict, mine: dict, seen: dict, n: int) -> list[dict]:
        shown = [(k, r) for k, r in seen.items() if k not in self.claimed_pages][:30]
        if not shown:
            return []
        order = list(range(len(shown)))
        if len(shown) > n:
            try:
                out = llm.ask(PICK.replace("{n}", str(n)), {"claim": self.claim, "need": mine, "results": [
                    {"n": i, "title": str(r.get("title"))[:140], "url": r["url"][:160], "snippet": str(r.get("snippet") or "")[:260]}
                    for i, (_, r) in enumerate(shown)]}, 200, 15)
                first = [_int(c.get("n") if isinstance(c, dict) else c) for c in out.get("open") or []]
                first = [i for i in dict.fromkeys(first) if i is not None and 0 <= i < len(shown)]
                order = first + ([i for i in order if i not in first] if len(first) < 2 else [])
            except llm.DigModelError as exc:
                self.errors.append(f"pick: {exc}")
        chosen = []
        for i in order:
            if len(chosen) >= n:
                break
            if self._claim(self.claimed_pages, shown[i][0]):     # a colleague may have taken it meanwhile
                chosen.append(shown[i][1])
        return chosen

    def _pages_each(self) -> int:
        """Pages per worker in the first round: what the cap allows after two searches per worker."""
        n = max(1, len(self.needs))
        return max(1, min(5, (int(self.budget.cap / tools.READ[2] + 0.001) - 2 * n) // n))

    @timed("read_pages")
    def _read(self, chosen: list[dict], need: dict, mine: dict, terms: set, round_no: int) -> None:
        if not chosen:
            return
        pool_one = ThreadPoolExecutor(1)
        # The fast batch reader takes the best picks while the budget allows, leaving each worker a later search.
        fresh = [r for r in chosen if not r.get("doc")]
        share = min(len(fresh), self._pages_each() if round_no == 1 else 4)
        fast = {tools.page_key(r["url"]) for r in fresh[:share]}
        batch = pool_one.submit(tools.extract, [r["url"] for r in fresh[:share]], str(need["evidence"]), self.budget) if share else None

        @timed("fetch_page")
        def opened(r):
            key = tools.page_key(r["url"])
            if key in fast:
                try:
                    doc = batch.result(timeout=22).get(key)
                except Exception:  # noqa: BLE001 - the one-page readers below still get their turn
                    doc = None
                if doc:
                    return {**r, **{k: v for k, v in doc.items() if v}}, ["batch: ok"]
            return tools.fetch(r, self.budget, timeout=max(5, min(12, self._left() - 8)))

        def one(r):
            page = {"round": round_no, "url": r["url"], "title": str(r.get("title"))[:200], "tool": r["tool"],
                    "need": need["id"], "outcome": "could not open", "attempts": []}
            doc, page["attempts"] = opened(r)
            if not doc or self.closed:
                return page
            doc = {**doc, "text": unescape_numbers(doc["text"])}
            keep = {"url": doc["url"], "title": doc.get("title") or doc["url"], "text": doc["text"][:150000],
                    "tables": doc.get("tables") or [], "kind": doc.get("kind")}
            with self.lock:
                if not self.closed:
                    self.docs.append(keep)             # its tables count even if reading runs late
            try:
                out = llm.ask(READ, {"claim": self.claim, "needs": [{"need": n["id"], "evidence": n["evidence"]} for n in self.needs],
                                     "page": {"title": keep["title"], "url": keep["url"], "kind": keep["kind"],
                                              "text": _passages(doc["text"], terms)}}, 1300, 30)
            except llm.DigModelError as exc:
                page["outcome"] = f"opened, reading failed ({exc})"
                return page
            body, kept, lost = _norm(doc["text"]), [], 0
            for rec in out.get("records") or []:
                if not isinstance(rec, dict):
                    continue
                quote = _norm(rec.get("supporting_passage") or "")
                if len(quote) < 20 or quote not in body:
                    lost += 1
                    continue
                if rec.get("relevance") == "low" and not rec.get("supports_or_contradicts") and not rec.get("values"):
                    continue                           # no figure and no bearing on the claim
                at = _int(rec.get("need"))
                kept.append({**rec, "need": need["id"] if at is None else at, "source_url": keep["url"], "source_title": keep["title"],
                             "source_type": f"{r['tool']}:{keep['kind']}", "round": round_no})
            leads = [{**l, "need": need["id"], "from": keep["url"]} for l in out.get("leads") or [] if isinstance(l, dict) and l.get("query")]
            page.update(outcome="read", records=len(kept), dropped=lost)
            with self.lock:
                if not self.closed:
                    self.records += kept
                    self.leads += leads
                    self.dropped += lost
            return page
        pool = ThreadPoolExecutor(len(chosen))
        try:
            jobs = [pool.submit(one, r) for r in chosen]
            # Most pages are back together; a straggler gets a few seconds more, then the worker moves on.
            # Its page still counts if it lands later, because records and tables are stored as they arrive.
            stop, done, grace = time.monotonic() + max(3, min(32, self._left() - 3)), set(), None
            while len(done) < len(jobs) and time.monotonic() < min(stop, grace or stop):
                done, _ = wait(jobs, timeout=0.3)
                if grace is None and len(done) >= max(1, math.ceil(0.6 * len(jobs))):
                    grace = time.monotonic() + 4
        finally:
            pool_one.shutdown(wait=False)
            pool.shutdown(wait=False, cancel_futures=True)
        late = {"round": round_no, "need": need["id"], "outcome": "out of time", "attempts": []}
        pages = [j.result() if j in done and j.exception() is None else {**late, "url": r["url"], "title": str(r.get("title"))[:200], "tool": r["tool"]}
                 for r, j in zip(chosen, jobs)]
        with self.lock:
            if not self.closed:
                self.pages += pages

    @timed("assess")
    def _assess(self, need: dict, mine: dict) -> list:
        with self.lock:
            recs = [r for r in self.records if r.get("need") == need["id"]]
            leads = [l for l in self.leads if l["need"] == need["id"]][-5:]
            tried = [s["query"] for s in self.searches if s["need"] == need["id"]]
        recs.sort(key=lambda r: {"high": 0, "medium": 1}.get(r.get("relevance"), 2))
        try:
            out = llm.ask(ASSESS, {"claim": self.claim, "need": mine, "leads": leads, "tried": tried, "findings": [
                f"[{r.get('relevance')}] {r.get('finding')} ({r.get('source_title')})" for r in recs[:8]]}, 500, 15)
        except llm.DigModelError as exc:
            self.errors.append(f"assess: {exc}")
            return []
        if out.get("status") in ("resolved", "partial", "missing") and not self.closed:
            need["status"], need["gap"] = out["status"], str(out.get("gap") or "")[:300]
        return [s for s in out.get("next") or [] if isinstance(s, dict)]

    @timed("fetch_tables")
    def data_worker(self) -> None:
        found, note = data.collect(self.claim, self.reading, timeout=max(10, self._left() - 15))
        with self.lock:
            if not self.closed:
                self.datasets, self.data_note = found, note
        self._mark("data_worker")

    # ---------------------------------------------------------- orchestrate
    def _enough(self) -> bool:
        """Past the first 60% of the time, stop as soon as the claim can be answered well: direct needs
        covered from several sources, and either a dataset in hand or nothing still missing."""
        if self._left() > 0.4 * (self.end - self.t0) or "data_worker" not in self.timings:
            return False
        direct = [n for n in self.needs if n["directness"] != "proxy"] or self.needs
        with self.lock:
            several = len({r["source_url"] for r in self.records}) >= 6
        covered = sum(n["status"] != "missing" for n in direct) >= max(1, math.ceil(len(direct) / 2))
        return several and covered and (bool(self.datasets) or all(n["status"] != "missing" for n in direct))

    def run(self) -> dict:
        pool = ThreadPoolExecutor(8)
        jobs = {pool.submit(self.data_worker): "data"}       # needs no plan, so it starts at once
        try:
            try:
                self.think_needs()
                self._mark("needs")
            except llm.DigModelError as exc:
                self.errors.append(f"planning: {exc}")
            jobs.update({pool.submit(self.worker, n): f"need {n['id']}" for n in self.needs})
            done: set = set()
            while self._left() > 0 and len(done) < len(jobs):
                done, _ = wait(jobs, timeout=min(1.0, max(0.05, self._left())))
                if self._enough():
                    self._mark("enough")
                    break
            for j in done:
                if j.exception() is not None:
                    self.errors.append(f"{jobs[j]}: {type(j.exception()).__name__}: {str(j.exception())[:120]}")
        finally:
            with self.lock:
                self.closed = True
            pool.shutdown(wait=False, cancel_futures=True)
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
                        "tables": sum(len(d["tables"]) for d in self.docs), "datasets": len(self.datasets),
                        "data_note": self.data_note, "rounds": self.rounds_run, "paid_usd": round(self.budget.spent, 5),
                        "seconds": round(time.monotonic() - self.t0, 1), "timings": self.timings},
            "docs": self.docs, "datasets": self.datasets, "errors": self.errors,
        }


def dig(claim: str, reading: dict | None = None, **kw) -> dict:
    """Everything pertinent to the claim, as evidence records and data. Never an answer."""
    return Dig(claim, reading, **kw).run()
