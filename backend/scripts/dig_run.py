"""Run one question through Breakpoint's interpret step, then the dig, and print everything it got.

    uv run python scripts/dig_run.py "your question" [--out file.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def reading_of(question: str) -> dict:
    """Breakpoint's own interpret step, unchanged, on the brain's configured model."""
    if not os.getenv("LLM_API_KEY"):
        key = Path.home() / ".config" / "breakpoint" / "llm.key"
        if key.exists():
            os.environ.update({"LLM_BASE_URL": "https://api.fortytwo.network/v1", "LLM_API_KEY": key.read_text().strip(),
                               "LLM_MODEL": "qwen/qwen3.8-27b", "LLM_DISABLE_THINKING": "1"})
    from brain.interpret import interpret
    from llm.client import Client
    item = interpret(Client(), question).model_dump(mode="json")
    keep = ("restatement", "category", "measure", "unit", "entities", "time", "comparison", "shape", "need", "facts", "topic")
    return {k: item.get(k) for k in keep}


def report(r: dict) -> str:
    w = lambda s, ind="    ": textwrap.fill(str(s), 110, initial_indent=ind, subsequent_indent=ind)  # noqa: E731
    out = [f"QUESTION: {r['claim']}", "", "BREAKPOINT READING:", w(r["reading"].get("restatement")), "",
           f"DIG ({r['model']}, mode {r['mode']}, areas {', '.join(r['areas'])})", "", "WHAT IT NEEDS:"]
    plan = {p.get("need"): p for p in r["plan"]}
    for n in r["needs"]:
        out.append(f"  [{n['id']}] {n['status'].upper():8} {n['evidence']}  ({n['directness']})")
        p = plan.get(n["id"]) or {}
        if p.get("specialist_terms"):
            out.append(w("terms: " + "; ".join(p["specialist_terms"]), "        "))
        if p.get("producers"):
            out.append(w("who collects it: " + "; ".join(p["producers"]), "        "))
        if n.get("gap") and n["status"] != "resolved":
            out.append(w("still missing: " + n["gap"], "        "))
    out += ["", "SEARCHES:"]
    for s in r["searches"]:
        out.append(f"  r{s['round']} {s['tool']:9} need {s['need']}: {s['query']}  -> {s['results']} results" + (f" ({s['error']})" if s["error"] else ""))
    out += ["", "PAGES:"]
    for p in r["pages"]:
        extra = f"{p.get('records', 0)} records" + (f", {p['dropped']} dropped" if p.get("dropped") else "") if p["outcome"] == "read" else "; ".join(p["attempts"])
        out.append(f"  r{p['round']} {p['outcome']:15} {p['url'][:100]}  ({extra})")
    out += ["", "EVIDENCE (quote checked on the page):"]
    for n in r["needs"]:
        recs = sorted([x for x in r["records"] if x.get("need") == n["id"]],
                      key=lambda x: {"high": 0, "medium": 1}.get(x.get("relevance"), 2))
        if not recs:
            continue
        out.append(f"  need [{n['id']}] {n['evidence']}")
        for x in recs:
            side = x.get("supports_or_contradicts") or "-"
            out.append(w(f"- [{x.get('relevance')}, {side}] {x.get('finding')}  <{x['source_url']}>", "      "))
    if r["leads"]:
        out += ["", "LEADS FOUND IN PAGES:"] + [f"  need {l.get('need')}: {l.get('name')}" for l in r["leads"][:20]]
    out += ["", "SUMMARY: " + json.dumps(r["summary"])]
    if r["errors"]:
        out.append("ERRORS: " + "; ".join(r["errors"]))
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--out")
    a = ap.parse_args()
    from dig import dig
    reading = reading_of(a.question)
    result = dig(a.question, reading)
    if a.out:
        Path(a.out).write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str))
    print(report(result))
    from brain import workbench
    bench = workbench.build(a.question, None, result)
    print("\nCOMPUTED:", "nothing computable" if not bench else "")
    for name, o in ([("main", bench["main"])] + [("explore", e) for e in bench["explore"]]) if bench else []:
        print(f"  {name:8} {o['name']:12} {o['chart'].get('kind'):10} rows {len(o['data']['rows']):4}  {o['label']}\n           {o['line']}")


if __name__ == "__main__":
    main()
