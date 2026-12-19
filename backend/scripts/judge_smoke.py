"""Release smoke against a local preview or a public Breakpoint origin.

Default: deterministic synthetic data only; no external provider calls.
--live: exercise four fresh questions on a free-only deployment, which may
consume configured LLM quota. Coverage is not factual accuracy: inspect the
source and observations separately. Exit nonzero for any failed expectation.
"""
import argparse
import json
import re
from functools import partial
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8010"
FRONTEND = "http://127.0.0.1:3100"
# Release experience target, not the browser per-stage safety timeout.
ANSWER_DEADLINE_SECONDS = 75
QUESTIONS = (
    ("rainfall", "What was the total rainfall in London in November 2026?", {"answered"}),
    ("population", "Which country had the larger population in 2024, Portugal or Greece?", {"answered"}),
    ("television", "Which has more episodes, Breaking Bad or Better Call Saul?", {"answered"}),
    ("unanswerable", "What was the population of the planet Atlantis in 2024?", {"stopped", "missing"}),
)


def origin(value):
    """Accept an HTTPS origin or a local HTTP preview, not credentials or paths."""
    u = urlsplit(value)
    if (not u.hostname or u.username is not None or u.password is not None
            or u.path not in ("", "/") or u.query or u.fragment
            or not (u.scheme == "https" or
                    (u.scheme == "http" and u.hostname in {"127.0.0.1", "localhost", "::1"}))):
        raise argparse.ArgumentTypeError("Use a bare HTTPS origin or loopback HTTP origin.")
    try:
        _ = u.port
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Invalid port.") from exc
    return value.rstrip("/")


def request(path, payload=None, *, base=BASE):
    req = Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json",
                           "User-Agent": "breakpoint-release-smoke/1.0"})
    start = perf_counter()
    with urlopen(req, timeout=150) as response:
        data = json.load(response)
    return data, perf_counter() - start


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_question(question, ask=request):
    print("\n" + question, flush=True)
    read, t = ask("/brain/interpret", {"question": question, "answer_first": True})
    elapsed = t
    source = {}
    if "answer" in read:
        result = read["answer"]
        print(f"  Direct answer {t:.2f}s", flush=True)
    else:
        reading = read["reading"]
        print(f"  Interpret {t:.2f}s | {reading.get('restatement')}", flush=True)
        print("  Reading details:", json.dumps({k: reading.get(k) for k in ("category", "depth", "comparison", "measure", "entities", "time", "issues")}), flush=True)
        if reading.get("blocking"):
            print("  STOP:", [issue.get("message") for issue in reading.get("issues", [])])
            return "stopped", t
        source, s = ask("/brain/source", {"question": question, "reading": reading,
                                          "decision_id": read.get("decision_id")})
        print(f"  Source {s:.2f}s | {source.get('route')}", flush=True)
        if source.get("tried"):
            print("  Source attempts:", source["tried"], flush=True)
        result, a = ask("/brain/answer", {"source_id": source["source_id"]})
        elapsed += s + a
        print(f"  Answer computation {a:.2f}s", flush=True)
    print(f"  Answer | {result.get('status')} | {result.get('line') or result.get('next')}", flush=True)
    print("  Provenance:", result.get("source") or (source.get("catalogue") or {}).get("provenance"))
    print(f"  Total {elapsed:.2f}s")
    if result.get("status") == "answered":
        require(bool(result.get("line")), "Answered without an answer line.")
        if result.get("kind") == "clarify":
            return "stopped", elapsed
        # All live release cases ask for external facts, not a calculation or
        # a model-memory explanation. A suggested reference alone is not proof.
        url = (result.get("source") or {}).get("url") or ""
        require(urlsplit(url).scheme in {"http", "https"} and bool(urlsplit(url).hostname),
                "Answered without a source URL.")
        require(not result["line"].startswith("Closest available measure"),
                "A proxy does not answer the requested measurement.")
    return result.get("status"), elapsed


def adjust(ask=request):
    print("\nOffline demo: direct adjustments", flush=True)
    demo, _ = ask("/demo/students", {})
    ds = demo["dataset_id"]
    options, _ = ask(f"/datasets/{ds}/adjust")
    require({"score", "study_hours", "cohort"} <= {c["name"] for c in options["columns"]},
            "Synthetic dataset is missing expected adjustment columns.")
    baseline, _ = ask(f"/datasets/{ds}/answer", {"question": demo["question"]})
    require(baseline.get("status") == "answered"
            and baseline["result"]["data_issues"]["n_used"] == 120, "Baseline must answer on 120 rows.")
    state = {"dataset_id": ds, "question": demo["question"]}

    def step(change):
        result, elapsed = ask(f"/datasets/{state['dataset_id']}/followup", {
            "question": state["question"], "followup": "Release smoke direct control",
            "change": change, "selection": state.get("selection"),
        })
        print(f"  {change['kind']} | {result.get('status')} | {elapsed:.2f}s")
        return result

    measured = step({"kind": "measure", "column": "study_hours"})
    receipt = measured["followup"]
    require(measured["status"] == "answered" and receipt["source"] == "control"
            and receipt["dataset_id"] == ds and receipt["selection"]["value_column"] == "study_hours",
            "Changing the measure must keep the original rows and select study_hours.")
    state.update(receipt)
    filtered = step({"kind": "filter", "column": "cohort", "keep": ["2024"]})
    receipt = filtered["followup"]
    require(filtered["status"] == "answered" and receipt["source"] == "control"
            and receipt["dataset_id"] != ds
            and filtered["result"]["data_issues"]["n_used"] == 62
            and filtered["suggestion"]["column_roles"]["value"] == "study_hours"
            and receipt["selection"]["value_column"] == "study_hours",
            "Chained filter must retain study_hours and use 62 rows.")
    state.update(receipt)
    invalid = step({"kind": "filter", "column": "__not_a_real_column__", "keep": ["none"]})
    require(invalid.get("status") == "missing"
            and invalid["followup"]["dataset_id"] == state["dataset_id"],
            "Invalid control must return missing without changing the dataset.")
    original, _ = ask(f"/datasets/{ds}/answer", {"question": demo["question"]})
    require(original["result"]["data_issues"]["n_used"] == 120
            and original["suggestion"]["column_roles"]["value"] == "score",
            "Original dataset must remain unchanged.")
    print("  PASS baseline, measure, chained filter, rejection and original source")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline-only", action="store_true", help="Default; no provider calls.")
    mode.add_argument("--live", action="store_true", help="Also run provider-backed questions.")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--via-frontend", action="store_true", help="Use port 3100 through Next.js.")
    target.add_argument("--base-url", type=origin, help="A deployed frontend origin, e.g. https://example.com.")
    parser.add_argument("--case", choices=[q[0] for q in QUESTIONS],
                        help="With --live, run just this question after the offline smoke.")
    parser.add_argument("--revision", help="Require both public services to report this full Git SHA.")
    args = parser.parse_args(argv)
    if args.revision and (not re.fullmatch(r"[0-9a-f]{40}", args.revision) or not (args.base_url or args.via_frontend)):
        parser.error("--revision requires a full lowercase Git SHA and a frontend target")
    if args.case and not args.live:
        parser.error("--case requires --live")
    base = (args.base_url or FRONTEND) + "/api/backend" if args.base_url or args.via_frontend else BASE
    ask = partial(request, base=base)
    print(f"Testing {base} ({'live + offline' if args.live else 'offline only'})", flush=True)
    failures = 0

    def check(label, action):
        nonlocal failures
        try:
            action()
            print(f"PASS: {label}", flush=True)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError, KeyError, AssertionError) as exc:
            failures += 1
            print(f"FAIL: {label}: {type(exc).__name__}: {exc}", flush=True)

    def health():
        result, _ = ask("/healthz")
        require(result.get("ok") is True, "Health endpoint not OK.")
        if args.revision:
            web, _ = request("/api/release", base=args.base_url or FRONTEND)
            for name, service in (("backend", result), ("frontend", web)):
                require(service.get("revision") == args.revision,
                        f"{name} revision mismatch: {service.get('revision')!r}")
                require(service.get("public_demo") is True, f"{name} public guard not enabled.")
            print(f"  Both services report {args.revision[:12]} in public-demo mode.")

    check("health", health)
    if failures:
        return 1
    check("offline adjustment chain", lambda: adjust(ask))
    if args.live:
        for name, question, expected in QUESTIONS:
            if args.case and args.case != name:
                continue

            def live_check():
                status, seconds = run_question(question, ask)
                require(seconds <= ANSWER_DEADLINE_SECONDS, f"Exceeded release latency target ({seconds:.2f}s).")
                require(status in expected, f"Expected {sorted(expected)}, got {status!r}.")

            check(name, live_check)
    print(f"\nRelease smoke: {'FAIL' if failures else 'PASS'} ({failures} failed checks)."
          " Live facts still require manual source verification.")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
