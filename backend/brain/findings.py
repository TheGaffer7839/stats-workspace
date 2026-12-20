"""Hand-over between the research dig and the brain.

The dig pulls everything pertinent (pages, studies, official figures) and returns verified evidence
records. The brain first tries its own NUMBERS path on the pages the dig read (tables -> compute ->
chart). When that cannot answer every fact, it answers in FINDINGS mode: a short verdict written only
from the verified records, with each record shown and sourced. Nothing found = an honest inconclusive.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed
import os
import re

from pydantic import Field

from contract import Model
from llm.client import structured

READING_KEYS = ("restatement", "category", "measure", "unit", "entities", "time", "comparison", "shape", "need", "facts", "topic")


def enabled() -> bool:
    return os.getenv("BREAKPOINT_DIG", "0").lower() in ("1", "true", "yes", "on")


def _warm() -> None:
    import time
    time.sleep(3)          # after the brain modules finish importing (dig.tools imports brain.reader)
    from dig import tools
    tools.warm()


if enabled() and os.getenv("DIG_WARM", "").lower() in ("1", "true", "yes"):
    import threading
    threading.Thread(target=_warm, daemon=True).start()


def reading(item) -> dict:
    data = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item or {})
    return {k: data.get(k) for k in READING_KEYS}


@timed("dig")
def run(question: str, item) -> dict:
    from dig import dig
    return dig(question, reading(item), deadline_s=float(os.getenv("DIG_DEADLINE_S", "75")),
               budget_usd=float(os.getenv("DIG_BUDGET_USD", "0.02")))


def tried(pile: dict) -> list[str]:
    s = pile.get("summary") or {}
    return [f"Research dig: {s.get('searches', 0)} searches, {s.get('pages_read', 0)} of {s.get('pages_tried', 0)} pages read, "
            f"{s.get('rounds', 0)} rounds"] + [f"{q['tool']}: {q['query']}" for q in (pile.get("searches") or [])[:12]]


def view(pile: dict) -> dict:
    """What the answer screen can show of the dig: needs with status, evidence records, pages tried."""
    keep = ("finding", "measured_variable", "values", "units", "sample_size", "methodology", "conditions",
            "limitations", "relevance", "supports_or_contradicts", "need", "supporting_passage",
            "source_url", "source_title", "source_type")
    order = {"high": 0, "medium": 1}
    recs = sorted(pile.get("records") or [], key=lambda r: order.get(r.get("relevance"), 2))
    return {"needs": [{k: n.get(k) for k in ("id", "evidence", "directness", "status", "gap")} for n in pile.get("needs") or []],
            "records": [{k: r.get(k) for k in keep} for r in recs[:40]],
            "pages": [{k: p.get(k) for k in ("url", "title", "outcome", "attempts")} for p in pile.get("pages") or []],
            "summary": pile.get("summary"), "model": pile.get("model"), "mode": pile.get("mode")}


class Verdict(Model):
    verdict: str = Field(default="inconclusive")   # supported | contradicted | mixed | inconclusive
    line: str = ""


VERDICT = (
    "You write the answer to a claim using ONLY the numbered verified findings (each from a real page). "
    "verdict: supported, contradicted, mixed or inconclusive (inconclusive when the findings do not measure "
    "the claim directly or are too thin). 'computed' holds results calculated from whole datasets: they outrank single "
    "quoted figures, so lead with them when present. line: at most 3 short plain sentences and 60 words: the "
    "verdict first, then the strongest figure on each side with a short source name in brackets, then the one "
    "caveat that matters most. Copy every number exactly as written in the findings; write no other number except years "
    "and numbers in the question. No hedging words beyond what the evidence requires, no markdown.")

NUM = re.compile(r"\d[\d,.]*")


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".,").replace(",", "") for n in NUM.findall(unescape_numbers(str(text)))}


@timed("compose")
def answer(client, question: str, item, pile: dict, bench: dict | None = None) -> dict | None:
    recs = [r for r in pile.get("records") or [] if r.get("relevance") in ("high", "medium")
            or r.get("supports_or_contradicts") in ("supports", "contradicts", "mixed")]
    if not recs and not bench:
        return None
    order = {"high": 0, "medium": 1}
    recs.sort(key=lambda r: (order.get(r.get("relevance"), 2), r.get("supports_or_contradicts") is None))
    shown = recs[:24]
    findings = [{"n": i, "finding": r.get("finding"), "values": r.get("values"), "conditions": r.get("conditions"),
                 "side": r.get("supports_or_contradicts"), "relevance": r.get("relevance"),
                 "source": r.get("source_title") or r.get("source_url")} for i, r in enumerate(shown)]
    computed = [{"n": "computed", "finding": f, "source": ", ".join(x["title"] for x in bench["main"].get("sources") or [])}
                for f in bench["main"]["findings"]] if bench and bench["main"]["measured"] else []
    allowed = set().union(_numbers(" ".join(c["finding"] for c in computed)), *(_numbers(f"{r.get('finding')} {r.get('supporting_passage')} {r.get('values')} {r.get('conditions')}")
                            for r in shown)) | _numbers(question)
    verdict, line = "inconclusive", ""
    try:
        v = structured(client, Verdict, VERDICT, {"claim": question, "computed": computed, "findings": findings}, 500)
        verdict = v.verdict if v.verdict in ("supported", "contradicted", "mixed", "inconclusive") else "inconclusive"
        if v.line and _numbers(v.line) <= allowed:
            line = v.line.strip()
    except Exception:  # noqa: BLE001 - the plain list below stands when no checked sentence is available
        pass
    if not line and computed:
        line = bench["main"]["line"]
    if not line:
        line = " ".join(f"{r.get('finding')} ({r.get('source_title') or r.get('source_url')})." for r in shown[:3])
    side = {"supports": "for", "contradicts": "against", "mixed": "mixed"}
    rows = [[r.get("finding") or "", ", ".join(map(str, r.get("values") or [])), side.get(r.get("supports_or_contradicts"), "context"),
             r.get("source_title") or r.get("source_url") or ""] for r in shown]
    missing = [n["evidence"] for n in pile.get("needs") or [] if n.get("status") != "resolved"]
    if not recs:
        shown = [{"finding": bench["main"]["line"], "source_title": x["title"], "source_url": x["url"],
                  "supporting_passage": ""} for x in bench["main"]["sources"]]
        rows = [[r["finding"], "", "computed", r["source_title"]] for r in shown]
    caveats = [f"Calculated in Python from: {'; '.join(x['title'] for x in bench['main'].get('sources') or [])}."] if computed else [f"Findings mode: written only from {len(shown)} findings whose quotes were checked on "
               f"{len({r['source_url'] for r in shown})} source pages; no new calculation."]
    if missing:
        caveats.append("Not settled by the evidence found: " + "; ".join(str(m) for m in missing[:4]) + ".")
    first = shown[0]
    out = {"status": "answered", "kind": "findings", "verdict": verdict, "line": line,
            "facts": [], "receipts": [], "offers": [], "caveats": caveats,
            "evidence": "“" + str(first.get("supporting_passage") or "")[:300] + "”",
            "quotes": [{"quote": str(r.get("supporting_passage") or "")[:300], "url": r["source_url"],
                        "title": r.get("source_title") or r["source_url"]} for r in shown[:8]],
            "source": {"name": first.get("source_title") or first["source_url"], "url": first["source_url"]},
            "table": {"columns": ["finding", "figures", "side", "source"], "rows": rows},
            "layers": {"headline": line, "found": [f.get("finding") for f in findings[:6]], "not_found": missing,
                       "searched": tried(pile), "suggestion": None},
            "tried": tried(pile), "next": None}
    if bench:
        from . import workbench
        if computed and bench["main"].get("sources"):
            first = bench["main"]["sources"][0]
            out["source"] = {"name": first["title"], "url": first["url"]}
        workbench.decorate(out, bench)
    return out


def inconclusive(question: str, item, pile: dict) -> dict:
    missing = [n["evidence"] for n in pile.get("needs") or []]
    line = ("Inconclusive: I searched and read the sources below but found no evidence that measures this. "
            "What would settle it: " + "; ".join(str(m) for m in missing[:3]) + ".") if missing else \
        "Inconclusive: no pertinent evidence was found."
    return {"status": "missing", "line": line, "options": [], "facts": [], "tried": tried(pile),
            "pages": [p.get("title") for p in pile.get("pages") or [] if p.get("outcome") == "read"],
            "layers": {"headline": line, "found": [], "not_found": missing, "searched": tried(pile), "suggestion": None}}
