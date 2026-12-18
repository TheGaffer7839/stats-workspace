"""Steps 2 and 3: the smallest table that answers the reading, then where it comes from.

Order: (a) the catalogue, chosen on what each entry's columns and coverage can
answer; (b) otherwise the matched playbook's source types and query patterns
through the existing discovery search/fetch, every candidate table scored
against the data need; (c) otherwise a plain what's-missing answer.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Literal
from urllib.parse import quote

from pydantic import Field, ValidationError

from contract import Model
from discovery.planner import build_queries
from discovery.playbook import load_all
from evidence.discovery import tables_for, validated_rows
from evidence.monid import public_url
from evidence.tables import parse_tables
from llm.client import ProviderError, structured
from sources import SourceFetchError, get_entry, list_entries, _today

from .interpret import Interpretation, blocking

STOP = {"the", "and", "of", "in", "for", "per", "by", "a", "an", "to", "on", "at", "with", "or", "vs",
        "number", "total", "value", "name", "year", "date", "count", "amount", "average", "rate"}


def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9%]+", str(text).lower())
    return {w[:6] for w in words if len(w) > 2 and w not in STOP}


# ---------------------------------------------------------------------------
# Step 2: the data need
# ---------------------------------------------------------------------------


def need(item: Interpretation, playbooks: dict | None = None) -> dict:
    playbooks = playbooks or load_all()
    doc = playbooks.get(item.category) or playbooks["_generic"]
    expected = doc.get("good_table", {}).get("expected_columns", [])
    rows = "one row per " + item.need.row
    return {
        "area": doc["area"],
        "label": doc["label"],
        "depth": item.depth,
        "row": item.need.row,
        "rows": rows,
        "columns": item.need.columns,
        "measure": item.measure,
        "unit": item.unit,
        "entities": [e.name for e in item.entities if e.status != "nonexistent"],
        "window": item.time.chosen,
        "window_default": item.time.default_used,
        "start": item.time.start.isoformat() if item.time.start else None,
        "end": item.time.end.isoformat() if item.time.end else None,
        "shape": item.shape,
        "comparison": item.comparison,
        "expected_columns": expected,
        "source_types": [s["type"] for s in sorted(doc["source_types"], key=lambda s: s["rank"])],
        "summary": (f"{rows}: " + ", ".join(item.need.columns)
                    + (f" · {item.time.chosen}" if item.time.chosen else "")),
    }


# ---------------------------------------------------------------------------
# Step 3a: the catalogue, by columns and coverage
# ---------------------------------------------------------------------------


def cards() -> list[dict]:
    """What each catalogue entry can answer: its columns, units and coverage."""
    out = []
    for entry in list_entries():
        out.append({
            "id": entry["id"],
            "name": entry["name"],
            "kind": entry["kind"],
            "coverage": entry["description"],
            "row": entry["shape"] or "",
            "label_columns": [c["name"] for c in entry["schema"] if c["kind"] != "quantity"],
            "measure_columns": [c["name"] + (f" ({c['unit']})" if c.get("unit") else "")
                                for c in entry["schema"] if c["kind"] == "quantity"],
            "params": [{"name": p["name"], "type": p["type"], "required": p["required"],
                        "default": p["default"]} for p in entry["params"]],
        })
    return out


class CatalogueChoice(Model):
    entry_id: str | None = None
    measure_column: str | None = None
    params: dict = Field(default_factory=dict)
    covers: Literal["fully", "partly", "no"] = "no"
    answer_by: Literal["value", "count", "sum", "mean"] = "value"
    group_column: str | None = None
    why: str = Field("", max_length=300)


CHOOSE = (
    "Pick the one catalogue entry whose columns and coverage can produce the table described in "
    "'need' for the reading. Judge by what the measure columns hold and what the coverage says "
    "(places, leagues, seasons, years, indicators, assets), never by shared words. A pinned entry "
    "matches only when its fixed coverage contains the asked period. covers: 'fully' when the entry "
    "holds the asked measure for the asked entities and period; 'partly' when it holds the measure but "
    "a narrower window, fewer entities or a close proxy (prefer 'partly' over 'no' then); 'no' when no "
    "column holds the measure (then entry_id null). answer_by: 'count' when the answer is how many "
    "matching rows there are, 'sum' or 'mean' when it is a total or an average over the rows in the "
    "window (e.g. a month of daily values), else 'value'. group_column: a label column whose groups the "
    "question compares (only when it compares groups), else null. measure_column: the column holding the "
    "asked measure (its name only). params: values for the entry's params that fetch exactly the need; "
    "omit params you would leave at their default; dates as YYYY-MM-DD; a season is its start year, 0 "
    "for the season in progress today. why: one plain sentence naming the columns and coverage that fit."
)


def fill_window(entry, params: dict, item: Interpretation, today: date) -> dict:
    """Required dates the model left out come from the reading's own window."""
    fields = entry.params.model_fields if entry.params is not None else {}
    out = dict(params)
    if "start" in fields and "end" in fields and fields["start"].is_required():
        end = item.time.end or today
        end = min(end, today)
        span = 31 if item.depth == "quick fact" else 365
        start = item.time.start or end - timedelta(days=span)
        out.setdefault("end", end.isoformat())
        out.setdefault("start", min(start, end).isoformat())
        # Daily series publish on business days only: a one-day window can be empty,
        # so a quick fact looks back ten days and reports the date of the value it uses.
        if item.depth == "quick fact":
            last = date.fromisoformat(str(out["end"])[:10])
            out["start"] = min(date.fromisoformat(str(out["start"])[:10]), last - timedelta(days=10)).isoformat()
    return out


def _clean_params(entry, params: dict, today: date, item: Interpretation | None = None) -> tuple[dict, list[str]]:
    """Validate the model's params against the entry. Returns (params, notes) or raises ValueError."""
    if entry.params is None:
        if params:
            raise ValueError("entry takes no params")
        return {}, []
    fields = entry.params.model_fields
    clean = {k: v for k, v in (params or {}).items() if k in fields and v not in (None, "")}
    notes = []
    for key in ("end",):
        value = clean.get(key)
        if isinstance(value, str) and value[:10] > today.isoformat():
            clean[key] = today.isoformat()
            notes.append(f"Data exists only up to today ({today.isoformat()}); the window ends there.")
    if item is not None:
        clean = fill_window(entry, clean, item, today)
    try:
        entry.params.model_validate(clean)
    except ValidationError as exc:
        raise ValueError(str(exc.errors()[0].get("msg", "invalid params"))) from None
    return clean, notes


def choose_catalogue(client, item: Interpretation, data_need: dict, *, today: date | None = None) -> dict | None:
    today = today or _today()
    payload = {
        "reading": {"restatement": item.restatement, "measure": item.measure, "unit": item.unit,
                    "entities": [e.name for e in item.entities], "time": item.time.model_dump(mode="json"),
                    "comparison": item.comparison, "direction": item.direction},
        "need": {k: data_need[k] for k in ("rows", "columns", "window", "shape")},
        "today": today.isoformat(),
        "catalogue": cards(),
    }
    choice = structured(client, CatalogueChoice, CHOOSE, payload, 500)
    if not choice.entry_id or choice.covers == "no":
        return None
    entry = get_entry(choice.entry_id)
    if entry is None:
        return None
    quantities = [c["name"] for c in entry.schema if c["kind"] == "quantity"]
    column = (choice.measure_column or "").split(" (")[0].strip() or None
    if column not in quantities:
        column = entry.primary.get("numeric") if entry.primary.get("numeric") in quantities else None
    try:
        params, notes = _clean_params(entry, choice.params, today, item)
    except ValueError:
        return None
    labels = [c["name"] for c in entry.schema if c["kind"] != "quantity"]
    group = choice.group_column if choice.group_column in labels else None
    if choice.covers == "partly":
        notes.append("Covers only part of what was asked" + (f": {choice.why[:160]}" if choice.why else "."))
    return {"entry_id": entry.id, "name": entry.name, "kind": entry.kind, "params": params,
            "measure_column": column, "covers": choice.covers, "answer_by": choice.answer_by,
            "group_column": group,
            "why": choice.why, "notes": notes}


# ---------------------------------------------------------------------------
# Step 3b: playbook source types through discovery, scored against the need
# ---------------------------------------------------------------------------

REF = re.compile(r"\[(?:\d+|[a-z]|note \d+|citation needed|[a-z] \d+)\]", re.I)


def score_table(rows: list[list[str]], data_need: dict, text: str = "") -> tuple[float, list[str]]:
    """How well one candidate table answers the need. Returns (score, reasons)."""
    header = " ".join(rows[0])
    body = " ".join(" ".join(r) for r in rows[1:60]).lower()
    want = _terms(" ".join(data_need["columns"] + [data_need["measure"] or ""]
                         + data_need.get("expected_columns", [])))
    have = _terms(header)
    shared = want & have
    score = 2.0 * len(shared)
    reasons = []
    if shared:
        reasons.append(f"{len(shared)} needed column terms in the header")
    entities = [e for e in data_need["entities"] if e]
    if entities:
        found = [e for e in entities if _entity_in(e, body + " " + text.lower())]
        if not found:
            return 0.0, ["none of the named things appear in the table"]
        score += 3.0 * len(found) / len(entities)
        reasons.append("names " + ", ".join(found))
    years = re.findall(r"\b(1[89]\d\d|20\d\d)\b", data_need.get("window") or "")
    if years and any(y in body or y in header for y in years):
        score += 1.5
        reasons.append("covers " + "/".join(sorted(set(years))))
    numeric = sum(1 for c in range(len(rows[0])) if _numeric_share([r[c] for r in rows[1:30]]) >= 0.6)
    if numeric == 0 and data_need["depth"] == "analysis":
        return 0.0, ["no numeric column"]
    score += min(numeric, 3) * 0.5 + min(len(rows) - 1, 40) / 40
    return round(score, 2), reasons


def _entity_in(name: str, text: str) -> bool:
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) > 2 and w not in STOP]
    if not words:
        return False
    hits = sum(1 for w in words if re.search(r"\b" + re.escape(w), text))
    return hits >= max(1, (len(words) + 1) // 2)


NUM = re.compile(r"^[\s$€£¥]*[-+−]?\d[\d,.\s]*(%|[kmb]n?|million|billion)?\s*$", re.I)


def _numeric_share(cells) -> float:
    cells = [c for c in cells if c.strip()]
    return sum(1 for c in cells if NUM.match(c)) / len(cells) if cells else 0.0


def wikipedia(http, query: str, *, pages: int = 2) -> list[dict]:
    """Keyless Wikipedia search, then the pages' own tables and lead text."""
    api = "https://en.wikipedia.org/w/api.php?format=json&formatversion=2&"
    status, body = http(api + "action=query&list=search&srlimit=%d&srsearch=%s" % (pages, quote(query)))
    if status != 200 or not body:
        return []
    docs = []
    for hit in body.get("query", {}).get("search", [])[:pages]:
        title = hit["title"]
        url = "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))
        status, page = http(api + "action=parse&prop=text&disableeditsection=1&page=" + quote(title))
        if status != 200 or not page or "parse" not in page:
            continue
        html = page["parse"]["text"]
        tables = []
        for table in parse_tables(html[:600000], require_header=True):
            table["rows"] = [[REF.sub("", c).strip() for c in row] for row in table["rows"]]
            tables.append(table)
        text = re.sub(r"<[^>]+>", " ", re.sub(r"<(table|style|script)\b.*?</\1>", " ", html[:200000], flags=re.S))
        text = REF.sub("", re.sub(r"&#\d+;|&[a-z]+;", " ", text))
        docs.append({"url": url, "title": title, "tables": tables, "text": " ".join(text.split())[:20000]})
    return docs


def web_candidates(item: Interpretation, data_need: dict, *, discovery=None, http=None,
                   playbooks: dict | None = None, limit: int = 4) -> dict:
    """Search with the playbook's query patterns, fetch, score every table against the need."""
    playbooks = playbooks or load_all()
    doc = playbooks.get(item.category) or playbooks["_generic"]
    queries = build_queries(item.restatement, doc, data_need["entities"],
                            [item.measure] if item.measure else [], item.time.chosen or "", [item.measure])
    query = queries[0] if queries else item.restatement
    plain = item.topic or " ".join(data_need["entities"][:2] + [item.measure or ""]).strip() or item.restatement
    docs, tried, receipts = [], [], []

    def monid():
        if discovery is None:
            return []
        found = discovery.search(" ".join(filter(None, [item.topic, item.restatement, query])), research=False)
        if found.get("status") != "sources":
            return []
        receipts.append(found["receipt"])
        urls = [s["url"] for s in found["sources"] if public_url(s["url"])][:3]
        if not urls:
            return []
        fetched = discovery.monid.fetch(urls, dataset=True)
        receipts.append(fetched["receipt"])
        out = []
        for d in fetched.get("documents", []):
            url = d.get("final_url") or d.get("url")
            if public_url(url):
                out.append({"url": url, "title": str(d.get("title") or url)[:300],
                            "tables": [{"rows": rows, "simple": True} for _, rows, _ in tables_for(d)],
                            "text": str(d.get("text") or "")[:20000]})
        return out

    def wiki():
        return wikipedia(http, plain) if http is not None else []

    with ThreadPoolExecutor(2) as pool:
        jobs = {"web search": pool.submit(monid), "Wikipedia": pool.submit(wiki)}
        for name, job in jobs.items():
            try:
                docs.extend(job.result(timeout=90))
                tried.append(name)
            except Exception as exc:  # one source failing must not sink the other
                tried.append(f"{name} (unavailable: {type(exc).__name__})")

    scored = []
    for d in docs:
        for i, table in enumerate(d["tables"]):
            if not table.get("simple") or table.get("nested"):
                continue
            rows = validated_rows([[c[:600] for c in r] for r in table["rows"][:501]])
            if not rows:
                continue
            score, reasons = score_table(rows, data_need, d.get("title", ""))
            if score >= 3:
                scored.append({"score": score, "reasons": reasons, "rows": rows, "url": d["url"],
                               "title": d["title"], "table": str(i + 1)})
    scored.sort(key=lambda c: -c["score"])
    return {"query": query, "queries": queries, "tried": tried, "candidates": scored[:limit],
            "documents": [{"url": d["url"], "title": d["title"], "text": d["text"]} for d in docs],
            "receipts": receipts}


# ---------------------------------------------------------------------------
# The whole sourcing step
# ---------------------------------------------------------------------------


def missing(item: Interpretation, data_need: dict, tried: list[str], reason: str | None = None) -> dict:
    stop = blocking(item)
    if stop:
        message = stop[0].message
        options = [o for i in stop for o in i.options][:3]
    else:
        message = reason or (f"I could not find a table with {data_need['summary']}.")
        options = []
    return {"route": "missing", "need": data_need, "tried": tried,
            "missing": {"message": message, "options": options,
                        "next": ["Paste your own table", "Search the web yourself"]}}


def source(client, item: Interpretation, *, discovery=None, http=None, today: date | None = None) -> dict:
    data_need = need(item)
    if blocking(item):
        return missing(item, data_need, [])
    tried = []
    try:
        pick = choose_catalogue(client, item, data_need, today=today)
        tried.append("catalogue")
    except ProviderError:
        pick = None
        tried.append("catalogue (model unavailable)")
    if pick:
        return {"route": "catalogue", "need": data_need, "tried": tried, "catalogue": pick}
    web = web_candidates(item, data_need, discovery=discovery, http=http)
    tried += web["tried"]
    if web["candidates"]:
        return {"route": "web", "need": data_need, "tried": tried, "web": web}
    out = missing(item, data_need, tried)
    out["web"] = {"documents": web["documents"], "query": web["query"], "receipts": web["receipts"]}
    return out
