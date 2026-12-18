"""Small fresh-question smoke test against the isolated preview (port 8010).

Exercises four questions and a deterministic dataset adjustment.
No paid Monid calls are initiated by the script; use the free-only preview.
Reports coverage and latency, not an accuracy benchmark: inspect the evidence.
"""
import argparse
import json
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8010"
QUESTIONS = (
    "What was the total rainfall in London in November 2026?",
    "Which country had the larger population in 2024, Portugal or Greece?",
    "Which has more episodes, Breaking Bad or Better Call Saul?",
    "What was the population of the planet Atlantis in 2024?",
)


def request(path, payload=None):
    req = Request(BASE + path, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json"})
    start = perf_counter()
    with urlopen(req, timeout=150) as response:
        data = json.load(response)
    return data, perf_counter() - start


def run_question(question):
    print("\n" + question, flush=True)
    read, t = request("/brain/interpret", {"question": question})
    reading = read["reading"]
    print(f"  Interpret {t:.2f}s | {reading.get('restatement')}", flush=True)
    if reading.get("blocking"):
        print("  STOP:", [issue.get("message") for issue in reading.get("issues", [])])
        return "stopped", t
    source, s = request("/brain/source", {"question": question, "reading": reading})
    print(f"  Source {s:.2f}s | {source.get('route')}", flush=True)
    result, a = request("/brain/answer", {"source_id": source["source_id"]})
    print(f"  Answer {a:.2f}s | {result.get('status')} | {result.get('line') or result.get('next')}", flush=True)
    print("  Provenance:", result.get("source") or source.get("catalogue", {}).get("provenance"))
    print(f"  Total {t+s+a:.2f}s")
    return result.get("status"), t+s+a


def adjust():
    print("\nOffline demo: direct adjustment", flush=True)
    demo, _ = request("/demo/students", {})
    ds = demo["dataset_id"]
    options, _ = request(f"/datasets/{ds}/adjust")
    col = next(c for c in options["columns"] if 2 <= len(c.get("values", [])) <= 16)
    value = col["values"][0]
    result, elapsed = request(f"/datasets/{ds}/followup", {
        "question": demo["question"], "followup": f"Keep {col['name']}: {value}",
        "change": {"kind": "filter", "column": col["name"], "keep": [value]},
    })
    receipt = result.get("followup") or {}
    assert receipt.get("source") == "control" and receipt.get("dataset_id") != ds, receipt
    print(f"  PASS exact filter | {receipt.get('label')} | {elapsed:.2f}s")
    invalid, _ = request(f"/datasets/{ds}/followup", {
        "question": demo["question"], "followup": "Invalid test column",
        "change": {"kind": "filter", "column": "__not_a_real_column__", "keep": ["none"]},
    })
    assert invalid.get("status") == "missing", invalid
    print("  PASS missing column rejected without model")


def main():
    global BASE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-only", action="store_true")
    parser.add_argument("--via-frontend", action="store_true",
                        help="Use the isolated Next.js rewrite proxy on port 3100, not the direct backend.")
    args = parser.parse_args()
    if args.via_frontend:
        BASE = "http://127.0.0.1:3100/api/backend"
    print(f"Testing {BASE}", flush=True)
    try:
        adjust()
        if not args.offline_only:
            for q in QUESTIONS:
                run_question(q)
        print("\nSmoke complete. Manually verify factual accuracy and source fit.")
        return 0
    except (HTTPError, URLError, TimeoutError, ValueError, KeyError, AssertionError, StopIteration) as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
