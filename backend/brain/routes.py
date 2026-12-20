"""HTTP steps of the understand-first pipeline: interpret -> source -> answer.

Each step is its own request so the page can show progress between them and
the person can correct the reading before anything is fetched.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed
import json
import re
import time
from collections import OrderedDict
from threading import Lock
from uuid import uuid4

import pandas as pd
from fastapi import HTTPException
from pydantic import Field, ValidationError

from contract import Model
from discovery.planner import plan as rule_plan
from discovery.playbook import load_all
from evidence.discovery import csv_bytes
from llm.client import ProviderError
from sources import SourceFetchError, fetch_entry, get_entry, public, _today

from . import quick, decision, research, reader, adjust, reference
from .interpret import Depth, Interpretation, blocking, interpret
from .source import _terms, choose_catalogue, fill_window, need, source, web_candidates


class TTL:
    def __init__(self, size=256, seconds=1800):
        self.size, self.seconds, self.items, self.lock = size, seconds, OrderedDict(), Lock()

    def put(self, key, value):
        with self.lock:
            self.items[key] = (time.monotonic(), value)
            self.items.move_to_end(key)
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return key

    def get(self, key):
        with self.lock:
            item = self.items.get(key)
            if item is None or time.monotonic() - item[0] > self.seconds:
                return None
            return item[1]


READINGS = TTL()
LATEST = TTL()   # the last reading of each text, corrected or not, for opening its analysis
HINTS = TTL()  # question -> the measure and group columns the catalogue match chose


class Ask(Model):
    answer_first: bool = True
    question: str = Field(min_length=3, max_length=400)
    previous: dict | None = None
    correction: str | None = Field(None, max_length=300)
    depth: Depth | None = None


class SourceAsk(Model):
    decision_id: str | None = None
    question: str = Field(min_length=3, max_length=400)
    reading: dict


class AnswerAsk(Model):
    source_id: str = Field(min_length=8, max_length=64)


def _key(question: str) -> str:
    return " ".join(question.split()).casefold()


@timed("interpret")
def read(client, question: str, *, previous=None, correction=None, depth=None) -> Interpretation:
    """Interpret once per question text; corrections and follow-ups always re-read."""
    key = _key(question)
    cached = READINGS.get(key) if not (previous or correction) else None
    item = cached or interpret(client, question, previous=previous, correction=correction)
    if depth and item.depth != depth:
        item = item.model_copy(update={"depth": depth})
    if not (previous or correction or depth):
        READINGS.put(key, item)      # one person's correction or follow-up is never reused for the next person's question
    LATEST.put(key, item)
    return item


def cached_reading(question: str) -> Interpretation | None:
    """The reading the Start page already made for this question. /answer itself
    stays model-free: with no reading it falls back to its own column rules."""
    return LATEST.get(_key(question))


def group_column(df: pd.DataFrame, item: Interpretation) -> str | None:
    """A label column the reading compares across (2–12 groups), by meaning-bearing terms."""
    want = _terms(" ".join([item.restatement] + item.need.columns))
    best, score = None, 0
    for column in df.columns:
        if pd.api.types.is_numeric_dtype(df[column]) or column in quick.TIME or not 2 <= df[column].nunique() <= 12:
            continue
        shared = len(want & _terms(column.replace("_", " ")))
        if shared > score:
            best, score = column, shared
    return best


SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
         "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
CELL = re.compile(r"^\s*(?P<cur>[$€£¥])?\s*(?P<num>[-+−]?\d[\d,]*(?:\.\d+)?)\s*"
                  r"(?P<scale>k|m|mn|b|bn|t|tn|thousand|million|billion|trillion)?\s*(?P<pct>%)?\s*$", re.I)


UNIT_CELL = re.compile(r"^\s*(?P<num>[-+−]?\d[\d,]*(?:\.\d+)?)\s*(?P<unit>(?:[^\d\s()][^\d()]{0,23}?)?)\s*(?:\(.*\))?\s*$")


def _unit_column(cells: list[str]) -> str | None:
    """'30.4 °C (86.7 °F)': a number with one consistent unit (and an optional converted value in
    brackets). Returns the unit when at least 80% of the cells have that same form."""
    found = [UNIT_CELL.match(c) for c in cells]
    units = {m.group("unit").strip() for m in found if m}
    if len(units) == 1 and sum(1 for m in found if m) / len(cells) >= 0.8:
        return units.pop() or "-"   # "-": a number with a converted value in brackets, no unit
    return None


def _cell(text: str):
    """A numeric cell. A one-letter scale (5M, 2b) counts only next to a currency sign: '1.8 m' may be metres."""
    m = CELL.match(unescape_numbers(text))
    if m and m.group("scale") and len(m.group("scale")) == 1 and not m.group("cur"):
        return None
    return m


FOOTNOTE = re.compile(r"(?<=\d)[*†‡§¶]+")


def tidy_numbers(rows: list[list[str]]) -> list[list[str]]:
    """Web cells like '12.5%', '1,234' or '$1.07B' become plain numbers so the analysis can use
    them; the unit and scale move into the header. Columns that are not mostly numeric stay as written."""
    # Footnote marks right after a number ("2,888*", "1.2†") are not part of it.
    rows = [rows[0]] + [[FOOTNOTE.sub("", unescape_numbers(c)) for c in r] for r in rows[1:]]
    header, body = rows[0], rows[1:]
    out = [list(header)] + [list(r) for r in body]
    for j in range(len(header)):
        cells = [r[j] for r in body if r[j].strip()]
        parsed = [_cell(c) for c in cells]
        if not cells:
            continue
        if sum(1 for m in parsed if m) / len(cells) < 0.8:
            unit = _unit_column(cells)
            if unit:
                for r in out[1:]:
                    m = UNIT_CELL.match(r[j])
                    if m:
                        r[j] = m.group("num").replace(",", "").replace("−", "-")
                if unit != "-" and unit not in header[j]:
                    out[0][j] = f"{header[j]} ({unit})"
            continue
        matched = [m for m in parsed if m]
        percent = all(m.group("pct") for m in matched)
        currency = {m.group("cur") for m in matched} - {None}
        for r in out[1:]:
            m = _cell(r[j])
            if not m:
                # The same number with a second figure in brackets ("6,650(7,088)"): keep the first.
                alt = UNIT_CELL.match(r[j])
                if alt and not alt.group("unit").strip() and "(" in r[j]:
                    r[j] = alt.group("num").replace(",", "").replace("−", "-")
                continue
            if m:
                value = float(m.group("num").replace(",", "").replace("−", "-"))
                value *= SCALE.get((m.group("scale") or "").lower(), 1)
                r[j] = f"{value:.10g}" if abs(value) < 1e15 else str(value)
        unit = "%" if percent else (currency.pop() if len(currency) == 1 else None)
        if unit and unit not in header[j]:
            out[0][j] = f"{header[j]} ({unit})"
    return out


def hints(question: str) -> dict:
    return HINTS.get(_key(question)) or {}


RANK = re.compile(r"^\s*(rank(ing)?|no\.?|#|pos(ition)?)\s*(\d+)?\s*$", re.I)


def table_fact(item: Interpretation, candidates: list[dict], parse) -> tuple[dict, int, pd.DataFrame] | None:
    """Python reads the value from a found table when it has a column for the measure:
    rank, compare or look up, never the model. Returns (fact, candidate index, frame)."""
    if item.comparison not in ("rank", "versus", "lookup"):
        return None
    for index, cand in enumerate(candidates[:3]):
        try:
            df = parse(csv_bytes(tidy_numbers(cand["rows"])))
        except ValueError:
            continue
        column = measure_column(df, item)
        # Only when the column plainly holds the measure; otherwise the model points at a cell.
        if not column or not _terms(" ".join([item.measure or "", item.unit or ""])) & _terms(column.replace("_", " ")):
            continue
        fact = quick.frame_fact(df, {}, item, column)
        # A lookup that matched no named row can degrade to an unrelated
        # table maximum. Let the existing passage step look for the value.
        if fact and not (item.comparison == "lookup" and fact["kind"] == "rank"):
            return fact, index, df
    return None


def measure_column(df: pd.DataFrame, item: Interpretation) -> str | None:
    """The numeric column that holds the reading's measure, by meaning-bearing terms."""
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c not in quick.TIME
               and not RANK.match(str(c)) and df[c].nunique() > 1]
    if len(numeric) == 1:
        return numeric[0]
    want = _terms(" ".join([item.measure or "", item.unit or ""] + item.need.columns))
    best, score = None, 0
    for column in numeric:
        shared = len(want & _terms(column.replace("_", " ")))
        if shared > score:
            best, score = column, shared
    return best


def current_season(entry, params: dict) -> int:
    """The season in progress for this entry's league, by the sports calendar."""
    from sources.sports import current
    league = params.get("league")
    if not league and entry.params is not None and "league" in entry.params.model_fields:
        league = entry.params.model_fields["league"].default
    return current(str(league or entry.id.split("-")[0]).upper())


def plan_from_reading(item: Interpretation, question: str) -> dict:
    """The /discover/plan contract, built from the reading instead of keyword rules."""
    playbooks = load_all()
    data_need = need(item, playbooks)
    doc = playbooks.get(item.category) or playbooks["_generic"]
    ranked = sorted(doc["source_types"], key=lambda e: e["rank"])
    from discovery.planner import build_queries
    measures = [item.measure] if item.measure else [m["name"] for m in doc["measures"][:2]]
    return {
        "area": doc["area"],
        "label": doc["label"],
        "data_need": {"entities": data_need["entities"], "measures": measures,
                      "window": item.time.chosen, "shape": item.shape, "columns": item.need.columns},
        "queries": build_queries(item.restatement, doc, data_need["entities"], measures, item.time.chosen,
                                 [item.measure] if item.measure else []),
        "source_types": [e["type"] for e in ranked],
        "sources": [{"rank": e["rank"], "type": e["type"], "examples": e["examples"], "finds": e["finds"]}
                    for e in ranked],
        "fallbacks": [f"{e['when']} -> {e['try']}" for e in doc["fallbacks"]],
        "flags": [i.message for i in item.issues],
        "reading": reading_json(item, question),
    }


def reading_in(reading: dict) -> dict:
    """The reading as sent back by the page, without the display-only fields reading_json adds."""
    out = {k: v for k, v in reading.items() if k not in ("question", "blocking", "assumption")}
    out["issues"] = [{k: v for k, v in i.items() if k != "severity"} for i in out.get("issues") or []]
    return out


def reading_json(item: Interpretation, question: str) -> dict:
    out = item.model_dump(mode="json")
    out["question"] = question
    hard = blocking(item)
    out["blocking"] = bool(hard)
    assumption = None
    for issue, shown in zip(item.issues, out["issues"]):
        # severity: block = cannot answer as asked; warning = a real problem with the question; info = how it was read
        shown["severity"] = ("block" if issue in hard else
                             "warning" if issue.kind in ("premise", "nonexistent", "impossible", "forecast") else "info")
        if issue.stop and issue not in hard:
            shown["stop"] = False
            if assumption is None:
                assumption = {"text": issue.message, "alternative": (issue.options or [None])[0]}
    out["assumption"] = assumption
    return out


@timed("chart")
def with_chart(answer, question, **evidence):
    """Presentation is optional. Even a serialization failure must leave the answer usable."""
    if answer.get("status") != "answered":
        return answer
    try:
        from .charts import from_evidence

        chart = from_evidence(answer, question, **evidence)
        if chart:
            json.dumps(chart, allow_nan=False)
            return {**answer, "chart": chart}
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Skipped optional chart (%s)", type(exc).__name__)
    return answer


def register(app, *, store, discovery, parse):
    decisions = TTL()
    sources_cache = TTL(size=64, seconds=900)

    def client():
        return app.state.llm

    @app.post("/brain/interpret")
    @timed("understand")
    def brain_interpret(body: Ask):
        try:
            decision_id = None
            if body.answer_first:
                try:
                    plan, answer = decision.decide(client(), body)
                except ProviderError:
                    plan, answer = None, None
                if answer and plan is not None:
                    if answer.get("kind") == "compute" and plan.path == "compute":
                        # Keep the plan so the person can change their numbers and recompute.
                        prior = (body.previous or {}).get("question", "")
                        context = " ".join(str(x or "") for x in (body.question, prior, body.correction))
                        answer["adjust"] = adjust.remember_calc(plan, context)
                    from . import analysis
                    shown = with_chart(answer, body.question, plan=plan)
                    try:
                        shown = analysis.attach(shown, body.question, None)
                    except Exception:
                        pass
                    return {"answer": shown}
                if plan is not None:
                    decision_id = decisions.put(uuid4().hex, (body.question, plan))
            item = read(client(), body.question, previous=body.previous, correction=body.correction,
                        depth=body.depth)
        except ProviderError:
            raise HTTPException(503, "Could not interpret that question right now. Try rephrasing it or search sources directly.") from None
        return {"reading": reading_json(item, body.question), "need": need(item), "decision_id": decision_id}

    @app.post("/brain/source")
    @timed("source")
    def brain_source(body: SourceAsk):
        try:
            item = Interpretation.model_validate_json(json.dumps(
                reading_in(body.reading)))
        except ValidationError:
            raise HTTPException(422, "The reading is not valid; interpret the question again.") from None
        today = _today()
        saved = decisions.get(body.decision_id) if body.decision_id else None
        if body.decision_id and (not saved or saved[0] != body.question):
            raise HTTPException(422, "Please ask the question again.")
        plan = saved[1] if saved else None
        reference_trace = []
        direct_reference = reference.episode_answer(body.question, item, app.state.http, today, trace=reference_trace)
        estimate = None
        if not direct_reference and plan and not blocking(item):
            estimate = research.derived(plan, body.question, item, client(), app.state.http, component)
        if direct_reference:
            result = {"route": "reference", "need": need(item), "tried": ["TVmaze regular episode lists"]}
        elif estimate:
            result = {"route":"estimate", "need":need(item), "tried":plan.parts}
        else:
            search = research.Search(discovery,item) if plan else discovery
            result = source(client(), item, question=body.question, discovery=search, http=app.state.http, today=today)
        if reference_trace:
            result["tried"] = reference_trace + result.get("tried", [])
        if result["route"] == "catalogue":
            pick = result["catalogue"]
            entry = get_entry(pick["entry_id"])
            HINTS.put(_key(body.question), {"value": pick["measure_column"], "group": pick.get("group_column")})
            pick["provenance"] = public(entry)["provenance"]
        out = {k: v for k, v in result.items() if k != "web"}
        if result.get("web"):
            web = result["web"]
            receipts = web.get("receipts", [])
            cands = []
            for c in web.get("candidates", []):
                meta = {"url": c["url"], "title": c["title"], "table": c["table"], "format": "HTML table",
                        "receipts": receipts}
                preview_id = discovery._put(discovery.previews,
                                            {"rows": tidy_numbers(c["rows"]), "meta": meta,
                                             "question": body.question}, 48)
                c["preview_id"] = preview_id
                cands.append({"preview_id": preview_id, "title": c["title"], "url": c["url"],
                              "columns": c["rows"][0], "sample": c["rows"][1:7], "n": len(c["rows"]) - 1,
                              "score": c["score"], "reasons": c["reasons"]})
            out["web"] = {"query": web.get("query"), "candidates": cands, "receipts": receipts}
        source_id = uuid4().hex
        sources_cache.put(source_id, {"question": body.question, "item": item, "result": result, "plan":plan, "estimate":estimate, "reference":direct_reference})
        out["source_id"] = source_id
        out["depth"] = item.depth
        return out

    @timed("catalogue")
    def catalogue_fact(question, item, pick, evidence=None):
        entry = get_entry(pick["entry_id"])
        params = dict(pick["params"])
        try:
            fetched = fetch_entry(entry.id, params, app.state.http)
            empty = not fetched.rows
        except SourceFetchError:
            if params.get("season") != 0:
                raise
            empty = True
        if empty and params.get("season") == 0:
            # Nothing for the season in progress yet: use last season and say so.
            params["season"] = current_season(entry, params) - 1
            fetched = fetch_entry(entry.id, params, app.state.http)
            pick.setdefault("notes", []).append(
                f"No data for the current season yet, so this is last season ({params['season']}).")
            pick["params"] = params
        df = pd.DataFrame(fetched.rows, columns=fetched.columns)
        if df.empty:
            return None, None, None
        if entry.id == "world-bank":
            df = research.scoped(df, question, item)
            if df.empty:
                return None, None, None
            item = item.model_copy(update={"measure":str(df.indicator.iloc[0])})
        column = pick.get("measure_column") or entry.primary.get("numeric")
        fact = quick.frame_fact(df, fetched.units, item, column, pick.get("answer_by", "value"),
                                pick.get("group_column"))
        if fact is None:
            alt = measure_column(df, item)
            fact = quick.frame_fact(df, fetched.units, item, alt) if alt and alt != column else None
        if fact and entry.id == "world-bank":
            fact["period"] = str(df.year.iloc[0])
            if len(df) == 1:
                row = df.iloc[0]
                fact.update(kind="lookup", line=f"{row.country} ({row.year}) — {row.indicator}: {quick.fmt(row['value'])} {row.unit}.")
            else:
                fact["line"] = f"{df.year.iloc[0]} — " + fact["line"]
        has_time = bool(entry.params and {"start", "season", "year"} & set(entry.params.model_fields))
        offers = quick.offers(item, df, column, fact, has_time=has_time)
        prov = public(entry)["provenance"]
        meta = fetched.meta or {}
        # Cite what was actually fetched for this answer, not the entry's first listed source.
        url = meta.get("url") or (fetched.provenance or {}).get("url") or prov.get("url") or prov.get("source_url")
        league = params.get("league") or meta.get("league")
        name = entry.name + (f" · {league}" if league else "")
        if evidence is not None and fact:
            evidence.update(fact=fact, item=item, frame=df, units=fetched.units)
        return fact, offers, {"name": name, "url": url, "provenance": dict(prov, url=url),
                              "period": (fact or {}).get("period") or meta.get("period")}

    def component(question):
        item = read(client(), question)
        if blocking(item):
            return None
        data = source(client(),item,question=question,discovery=research.Search(discovery,item),http=app.state.http)
        if data["route"]=="catalogue" and data["catalogue"]["covers"]=="fully":
            fact,_,src = catalogue_fact(question,item,data["catalogue"])
        else:
            found = table_fact(item,(data.get("web") or {}).get("candidates",[]),parse)
            if not found:
                return None
            fact,index,_ = found
            cand = data["web"]["candidates"][index]
            src = {"name":cand["title"],"url":cand["url"]}
        if not fact or fact["kind"] not in ("lookup","series","sum","mean","count"):
            return None
        return {"value":fact["value"],"label":fact["line"],"source":src,
                "period":fact.get("period") or src.get("period") or item.time.chosen}

    @app.post("/brain/answer")
    @timed("answer")
    def brain_answer(body: AnswerAsk):
        saved = sources_cache.get(body.source_id)
        if saved is None:
            raise HTTPException(404, "This search expired; ask again.")
        evidence = {}
        answer = finish(saved, evidence)
        from . import analysis
        item, question = saved["item"], saved["question"]
        if (answer.get("status") == "answered" and analysis.wants_series(item) and analysis.points(answer) <= 1
                and not saved.get("reference") and not analysis.complete_annual_series(answer, item)):
            # "Since X" / "over time" with one point: go and fetch the series before answering.
            try:
                found = reader.answer(client(), question, item, app.state.http, getattr(discovery, "monid", None))
            except Exception:
                found = None
            if found and found.get("status") == "answered" and analysis.points(found) >= 3:
                found.setdefault("caveats", []).append("The first source had one reading; this series was read from pages.")
                answer = found
        try:
            if answer.get("status") == "answered" and answer.get("kind") == "read":
                # FLOW 5-8: keep the full data, analyse it in Python, offer charts, tweaks, drill-downs and comparisons.
                answer = analysis.enrich(answer, question, item)
                # Reader analysis owns its chart decision, including intentional abstention.
                return answer
            answer = with_chart(answer, question, **evidence)
            return analysis.attach(answer, question, item)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("analysis skipped")
            return with_chart(answer, question, **evidence)

    def finish(saved, evidence):
        question, item, result = saved["question"], saved["item"], saved["result"]
        plan = saved.get("plan")
        if saved.get("reference"):
            answer = saved["reference"]
            frame = pd.DataFrame(answer["table"]["rows"], columns=answer["table"]["columns"])
            fact = {"kind": answer["kind"], "column": "Regular episodes", "value": int(frame["Regular episodes"].max()),
                    "rows": [r for _, r in frame.iterrows()]}
            evidence.update(fact=fact, item=item, frame=frame, units={"Regular episodes": "episodes"})
            return answer
        if saved.get("estimate"):
            return saved["estimate"]
        reader_state = {}
        answer = resolve(question,item,result,plan,evidence,reader_state)
        # Only a verified catalogue answer stands on its own; loose web tables/passages, proxies
        # and misses all go through the reader (retrieve -> read anything -> verify).
        # A catalogue answer that names none of the things asked about answered a different question.
        named = [w for e in item.entities for w in re.findall(r"[a-z]{4,}", e.name.lower())]
        off_subject = bool(named) and answer["status"]=="answered" and answer.get("kind") in ("rank","lookup") and not any(re.search(rf"\b{re.escape(w)}\b", str(answer.get("line","")).lower()) for w in named)
        if answer["status"] == "answered" and not off_subject:
            line_now = str(answer.get("line", ""))
            t = item.time
            asked_year = t.start.year if (t.start and t.end and t.start.year == t.end.year and not t.default_used
                                          and str(t.start.year) in question) else None
            years_shown = set(re.findall(r"\b(?:19|20)\d\d\b", line_now))
            # One thing asked, but the catalogue ranked or compared other rows; or the year asked is not the one shown.
            whole = [re.findall(r"[a-z0-9]+", e.name.lower()) for e in item.entities]
            line_words = " " + " ".join(re.findall(r"[a-z0-9]+", line_now.lower())) + " "
            # One thing asked: a table lookup must name it as written ("FIFA Club World Cup" is not "FIFA World Cup").
            partial_name = (len(whole) == 1 and len(whole[0]) >= 2 and answer.get("kind") in ("lookup", "table")
                            and " " + " ".join(whole[0]) + " " not in line_words)
            # Wikidata property ids are guessed by the model; its values are not trusted on their own.
            guessed = (answer.get("next") or {}).get("entry_id") == "wikidata"
            # A sum or average of percentages / rates across rows is not the rate asked for ("852% home wins").
            pooled_rate = (answer.get("kind") in ("sum", "mean") and
                           re.search(r"percent|%|per game|per cent|rate|average", line_now.lower()) is not None)
            off_subject = (partial_name or guessed or pooled_rate
                           or (len(item.entities) <= 1 and item.comparison not in ("rank", "versus", "list")
                            and answer.get("kind") in ("versus", "rank"))
                           or bool(asked_year and years_shown and str(asked_year) not in years_shown))
        weak = answer["status"]=="answered" and (off_subject or str(answer.get("line","")).startswith("Closest available measure")
                                                 or answer.get("kind") in ("passage","table") or not (answer.get("next") or {}).get("kind")=="catalogue")
        if (answer["status"]=="missing" or weak) and not blocking(item):
            # FLOW 4-6: retrieve pages, read any content, verify every value against its quote.
            if "result" in reader_state:
                found = reader_state["result"]
            else:
                try:
                    found = reader.answer(client(), question, item, app.state.http, getattr(discovery, "monid", None))
                except (ProviderError, SourceFetchError, ValueError, LookupError):
                    found = None
                reader_state["result"] = found
            if found and found["status"]=="answered":
                return found
            # A loose web-table value the reader could not verify is not shown (068/074: a launch year read as a mass).
            value = answer.get("value")
            yearish = (isinstance(value, (int, float)) and float(value).is_integer() and 1600 <= value <= 2100
                       and not re.search(r"year|date|founded|built|born|opened|since", (item.measure or "").lower()))
            unverified_table = (answer.get("kind") in ("lookup", "rank", "table") and yearish
                                and (answer.get("next") or {}).get("kind") != "catalogue")
            if (answer["status"]=="answered" and not off_subject and not unverified_table
                    and not str(answer.get("line","")).startswith("Closest available measure")):
                return answer
            if unverified_table:
                answer = {"status": "missing", "tried": answer.get("tried", []), "line": "", "options": []}
            if found:
                answer.setdefault("tried", []).extend(found.get("tried", []))
            if off_subject:
                # A value about something else is never shown as the answer: report what was not found.
                answer = {"status": "missing", "tried": answer.get("tried", []), "line": "", "options": []}
        # A complete match takes precedence over optional component ideas.
        partial = result.get("catalogue", {}).get("covers") == "partly"
        if plan and (answer["status"]=="missing" or partial) and not blocking(item):
            alternative = research.retry_parts(question,client(),plan)
            if alternative != plan:
                estimate = research.derived(alternative,question,item,client(),app.state.http,component)
                if estimate:
                    return estimate
                plan = alternative
            if answer["status"]=="answered":
                return answer
            # One bounded alternative, never present a proxy as the requested observation.
            if plan.proxy and _key(plan.proxy)!=_key(question):
                try:
                    alt = read(client(), plan.proxy)
                    if not blocking(alt):
                        other = source(client(),alt,question=plan.proxy,discovery=research.Search(discovery,alt),http=app.state.http)
                        candidate = resolve(plan.proxy,alt,other,plan,evidence,{})
                        about = not named or any(re.search(rf"\b{re.escape(w)}\b", str(candidate.get("line", "")).lower())
                                                 for w in named)
                        about = (about and (candidate.get("next") or {}).get("entry_id") != "wikidata"
                                 and candidate.get("kind") not in ("sum", "mean", "count"))
                        if candidate["status"]=="answered" and about:
                            if not str(candidate.get("line", "")).startswith("Closest available measure"):
                                candidate["line"]="Closest available measure — "+candidate["line"]
                            candidate["caveats"].insert(0,f"This answers “{plan.proxy}” instead of measuring {item.measure} directly.")
                            return candidate
                except (ProviderError, SourceFetchError, ValueError, LookupError):
                    pass
        if answer["status"] == "missing":
            read_result = reader_state.get("result") or {}
            if read_result.get("dig"):
                answer["dig"] = read_result["dig"]      # what the research dig searched, read and found
            from .facts import facts as _facts, describe as _describe
            answer["line"] = read_result.get("line") or (
                "I couldn’t find " + "; ".join(_describe(f) for f in _facts(item)) + ".")
            # One suggestion at most, and only when nothing at all was found.
            answer["options"] = [o["question"] for o in decision.offers(plan)][:1] if plan else []
        return answer

    def read_first(question, item, reader_state, web=None):
        """FLOW 4-6 before the older web-table and passage paths: retrieve, read, verify."""
        if blocking(item) or "result" in reader_state:
            return None
        try:
            found = reader.answer(client(), question, item, app.state.http, getattr(discovery, "monid", None), prefetched=web)
        except (ProviderError, SourceFetchError, ValueError, LookupError):
            found = None
        reader_state["result"] = found
        return found if found and found["status"] == "answered" else None

    @timed("resolve")
    def resolve(question,item,result,plan,evidence,reader_state):
        route = result["route"]
        if not plan and item.depth == "analysis" and route == "catalogue":
            pick = result["catalogue"]
            return {"status": "analysis", "next": {"kind": "catalogue", "entry_id": pick["entry_id"],
                                                   "params": pick["params"], "numeric": pick["measure_column"],
                                                   "why": pick["why"]}}
        if not plan and item.depth == "analysis" and route == "web":
            best = result["web"]["candidates"][0]
            return {"status": "analysis", "next": {"kind": "web", "preview_id": best["preview_id"],
                                                   "title": best["title"], "url": best["url"]}}
        notes = []
        if route == "catalogue":
            pick = result["catalogue"]
            notes += pick.get("notes", [])
            try:
                fact, offers, src = catalogue_fact(question, item, pick, evidence)
                notes += [n for n in pick.get("notes", []) if n not in notes]
                problem = None if fact else "no value matched the question"
            except (SourceFetchError, ValueError, LookupError) as exc:
                fact, offers, src = None, None, None
                problem = str(exc)
                notes.append(f"Tried {pick['name']} first; it returned nothing usable ({exc})")
            if not fact:
                # One more pick, told what failed: another entry may hold the same answer.
                try:
                    second = choose_catalogue(client(), item, result["need"], question=question, tried={pick["entry_id"]: problem})
                except ProviderError:
                    second = None
                if second:
                    try:
                        fact, offers, src = catalogue_fact(question, item, second, evidence)
                        if fact:
                            pick = second
                            notes = [n for n in notes if not n.startswith("Covers only part")]
                            notes += [n for n in second.get("notes", []) if n not in notes]
                    except (SourceFetchError, ValueError, LookupError) as exc:
                        notes.append(f"Then tried {second['name']}; it returned nothing usable ({exc})")
            if fact:
                if plan and pick.get("covers")=="partly":
                    fact["line"]="Closest available measure — "+fact["line"]
                if fact.get("scope"):
                    notes.append(fact["scope"])
                table = pd.DataFrame(fact["rows"]).head(5).astype(object)
                return {"status": "answered", "line": fact["line"], "kind": fact["kind"],
                        "source": src, "offers": offers, "caveats": notes,
                        "table": {"columns": list(table.columns),
                                  "rows": table.where(table.notna(), None).values.tolist()},
                        "next": {"kind": "catalogue", "entry_id": pick["entry_id"], "params": pick["params"],
                                 "numeric": fact["column"], "why": pick["why"]}}
            # The catalogue did not answer: its coverage remarks no longer apply.
            notes = [n for n in notes if not n.startswith("Covers only part")]
            early = read_first(question, item, reader_state)
            if early:
                return early
            web = web_candidates(item, result["need"], discovery=research.Search(discovery,item) if plan else discovery, http=app.state.http)
            result = {**result, "web": web}
        if route != "catalogue":
            early = read_first(question, item, reader_state, result.get("web"))
            if early:
                return early
        web = result.get("web") or {}
        candidates, documents = web.get("candidates", []), web.get("documents", [])
        found = table_fact(item, candidates, parse) if not blocking(item) else None
        if found:
            fact, index, df = found
            evidence.update(fact=fact, item=item, frame=df)
            c = candidates[index]
            table = pd.DataFrame(fact["rows"]).head(5).astype(object)
            nxt = {"kind": "web", "preview_id": c["preview_id"], "title": c["title"], "url": c["url"]} \
                if c.get("preview_id") else None
            if fact.get("scope"):
                notes.append(fact["scope"])
            return {"status": "answered", "line": fact["line"], "kind": fact["kind"],
                    "source": {"name": c["title"], "url": c["url"]},
                    "offers": quick.offers(item, df, fact["column"], fact, has_time=False), "caveats": notes,
                    "table": {"columns": list(table.columns), "rows": table.where(table.notna(), None).values.tolist()},
                    "next": nxt}
        if not blocking(item) and (candidates or documents):
            fact = quick.web_fact(client(), item, question, candidates, documents)
            if fact:
                df = None
                if fact["kind"] == "table":
                    try:
                        df = parse(csv_bytes(candidates[fact["candidate"]]["rows"]))
                    except ValueError:
                        df = None
                offers = quick.offers(item, df, None, None, has_time=True)
                nxt = None
                if fact["kind"] == "table" and candidates[fact["candidate"]].get("preview_id"):
                    c = candidates[fact["candidate"]]
                    nxt = {"kind": "web", "preview_id": c["preview_id"], "title": c["title"], "url": c["url"]}
                return {"status": "answered", "line": fact["line"], "kind": fact["kind"],
                        "evidence": fact["evidence"], "source": {"name": fact["source"]["title"],
                                                                 "url": fact["source"]["url"]},
                        "offers": offers, "caveats": notes + ["Value quoted from the source as written."],
                        "next": nxt}
        stop = blocking(item)
        message = stop[0].message if stop else (result.get("missing") or {}).get("message") \
            or f"None of the sources I tried hold {result['need']['summary']}."
        options = [o for i in stop for o in i.options][:3]
        return {"status": "missing", "line": message, "options": options, "tried": result.get("tried", []),
                "need": result["need"]["summary"], "caveats": notes}

    return {"read": read, "plan": plan_from_reading, "rule_plan": rule_plan}
