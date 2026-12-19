"""Check the existing exact episode reference route without a running app or LLM.

This reproduces the interpreter wording and implicit date scope from the live
release smoke. Uses only the already registered public TVmaze HTTP endpoint.
"""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import reference
from brain.interpret import Interpretation
from sources import _today, default_http_get


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("titles", nargs=2, help="Two exact completed TV series titles")
    args = parser.parse_args(argv)
    a, b = args.titles
    today = _today()
    question = f"Which has more episodes, {a} or {b}?"
    reading = Interpretation.model_validate({
        "restatement": question,
        "category": "film-tv", "depth": "quick fact", "comparison": "versus",
        "measure": "total number of episodes of each TV series",
        "entities": [{"name": title, "kind": "work", "status": "real", "named": True} for title in args.titles],
        "time": {"asked": "", "chosen": "all aired episodes up to today", "default_used": True, "end": today},
        "shape": "entities with attributes", "issues": [],
        "need": {"row": "TV series", "columns": ["title", "total episodes"]},
    })
    print("Route eligibility:", reference._eligible(question, reading, today), flush=True)
    trace = []
    start = perf_counter()
    result = reference.episode_answer(question, reading, default_http_get, today, trace=trace)
    print("Source attempts:", trace, flush=True)
    print(f"Elapsed: {perf_counter() - start:.2f}s", flush=True)
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
    return int(result is None)


if __name__ == "__main__":
    raise SystemExit(main())
