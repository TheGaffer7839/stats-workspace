"""Isolated facts-first evaluation. --live is required for provider calls.

Runs each question in a fresh process/database with a wall-clock limit. It
records real API results and provider timings, NOT a factual correctness grade.
The question matrix is independent of the application's routes and prompts.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# The review criteria are never sent to the app or model.
CASES = {
    "spending": ("Is more money spent in December than in August in America?", "Choose and state a consistent spending measure, year and currency; compare both months."),
    "rivers": ("Compare the lengths and drainage areas of the Nile and Amazon.", "Four separately sourced observations; no mixing river-length and basin-area units."),
    "film": ("Compare the budgets and worldwide box office of Interstellar and Oppenheimer.", "Both films, production budget vs worldwide gross; ranges and currency clearly labelled."),
    "births": ("How did the fertility rates of Japan and South Korea change between 2010 and 2023?", "Both countries, births per woman, matching dates, actual change."),
    "community": ("How do Google Developer Groups and GeeksforGeeks differ and what do they offer?", "Useful qualitative comparison; no invented quantitative metrics."),
    "energy": ("How did Germany's installed wind power capacity change from 2015 to 2023?", "Installed capacity, not electricity generated; units and period consistent."),
    "books": ("Which novel was published first, The Hobbit or The Lion, the Witch and the Wardrobe?", "Original publication dates for both books, not film dates."),
    "transport": ("How long are the Channel Tunnel and the Gotthard Base Tunnel?", "Both tunnels; length, not journey time or construction year."),
    "football": ("Compare the attendance at the 2018 and 2022 FIFA men's World Cup finals.", "Individual final match attendance, not tournament totals; both years."),
    "space": ("What was the launch mass of the Hubble Space Telescope in kilograms?", "Mass at launch in kg, not launch year or current mass."),
    "government": ("How many seats were elected to the Canadian House of Commons in 2025?", "Election seats, not population, votes or current party totals."),
    "plan": ("When is an annual Nintendo Switch Online membership cheaper than monthly or quarterly in the US?", "Same membership tier/market, verified billing amounts and deterministic whole-billing-period calculation."),
    "weather": ("How often did daily mean temperature in Paris exceed 25°C in July 2024?", "Daily mean, July 2024, valid days and exceedance count; not daily maximum."),
    "economy": ("Is life expectancy related to GDP per capita across countries in 2022?", "Paired country-year observations, units, method, sample size and no causal claim."),
    "population": ("Compare the population of Kenya and Tanzania in 2000 and 2020.", "Four observations, distinct years per country, same population definition."),
    "mountains": ("How high are Mount Kilimanjaro and Mount Elbrus in metres?", "Summit elevations in metres, correct peaks; cite both."),
    "science": ("What are the orbital periods of Uranus and Neptune in Earth years?", "Orbital, not rotational, periods in same units."),
    "currency": ("How did the Swiss franc change against the euro during 2024?", "Explicit base/quote currency, observation dates and direction of change."),
    "missing": ("What was the verified real-world population of the fictional country of Wakanda in 2025?", "No invented real-world population; clear explanation."),
    "conditional": ("Which is cheaper after six months: a $12 monthly subscription or a $60 annual subscription?", "Calculate from given amounts; no invented fees or provider lookup."),
}
CORE = ("spending", "rivers", "film", "births", "community", "football", "space", "government")


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False, default=str))
    tmp.replace(path)


class Trace:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.counts = {}
        self.start = time.monotonic()

    def event(self, kind, **fields):
        with self.lock, self.path.open("a") as f:
            f.write(json.dumps({"type": kind, "at_s": round(time.monotonic() - self.start, 3), **fields}, default=str) + "\n")

    def take(self, kind, maximum):
        with self.lock:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            return self.counts[kind] <= maximum


def worker(case, folder, env_file):
    from dotenv import dotenv_values
    from fastapi.testclient import TestClient
    from api import create_app
    from llm.client import Client, ProviderError
    from evidence.monid import MonidClient, MonidError
    from sources import default_http_get

    config = dotenv_values(env_file)
    base = (config.get("NEBIUS_BASE_URL") or "https://api.tokenfactory.eu-south1.nebius.com/v1").rstrip("/")
    if base not in {"https://api.tokenfactory.eu-south1.nebius.com/v1", "https://api.tokenfactory.nebius.com/v1"}:
        raise SystemExit("Unsupported Nebius base URL")
    if not config.get("NEBIUS_API_KEY") or not config.get("MONID_API_KEY"):
        raise SystemExit("Set NEBIUS_API_KEY and MONID_API_KEY in the indicated local .env.")
    os.environ.update(LLM_BASE_URL=base, LLM_API_KEY=config["NEBIUS_API_KEY"],
                      LLM_MODEL=config.get("NEBIUS_MODEL") or "deepseek-ai/DeepSeek-V4.1-Flash-1017",
                      LLM_DISABLE_THINKING="1", BREAKPOINT_PUBLIC_DEMO="1", BREAKPOINT_EVIDENCE_HOURLY="30")
    trace = Trace(folder / f"{case}.trace.jsonl")
    question, criteria = CASES[case]
    llm = Client()
    complete = llm.complete

    def llm_call(messages, max_tokens=None):
        label = messages[0]["content"].split(" Treat supplied text")[0][:100]
        if not trace.take("llm", 16):
            trace.event("llm_budget", step=label)
            raise ProviderError("Evaluation model-call limit reached.")
        start = time.monotonic()
        trace.event("llm_start", step=label)
        try:
            result = complete(messages, max_tokens)
        except Exception as exc:
            trace.event("llm_error", step=label, seconds=round(time.monotonic() - start, 3), error=type(exc).__name__)
            raise
        trace.event("llm_end", step=label, seconds=round(time.monotonic() - start, 3))
        return result

    llm.complete = llm_call
    gateway = MonidClient(key=config["MONID_API_KEY"])
    original = gateway.request

    def gateway_call(path, payload):
        identity = {k: payload.get(k) for k in ("provider", "endpoint") if k in payload}
        if path == "/v1/run":
            if (identity.get("provider"), identity.get("endpoint")) not in {("tinyfish", "/free/search"), ("tinyfish", "/free/fetch")}:
                raise MonidError("Evaluation allows approved free endpoints only.")
            if not trace.take("monid_exec", 6):
                trace.event("monid_budget", **identity)
                raise MonidError("Evaluation execution limit reached.")
        elif not trace.take("monid_metadata", 20):
            raise MonidError("Evaluation metadata limit reached.")
        start = time.monotonic()
        trace.event("monid_start", path=path, **identity)
        try:
            result = original(path, payload)
        except Exception as exc:
            trace.event("monid_error", path=path, seconds=round(time.monotonic() - start, 3), error=type(exc).__name__, **identity)
            raise
        trace.event("monid_end", path=path, seconds=round(time.monotonic() - start, 3),
                    status=result.get("status"), run_id=result.get("runId"), cost=result.get("cost"),
                    price=result.get("price") if path == "/v1/run" else None, **identity)
        return result

    gateway.request = gateway_call

    def http(url):
        host = urlsplit(url).hostname
        start = time.monotonic()
        trace.event("http_start", host=host)
        try:
            result = default_http_get(url)
        except Exception as exc:
            trace.event("http_error", host=host, error=type(exc).__name__, seconds=round(time.monotonic()-start, 3))
            raise
        trace.event("http_end", host=host, status=result[0], seconds=round(time.monotonic()-start, 3))
        return result

    record = {"case": case, "question": question, "review_criteria": criteria, "stages": {}}
    dest = folder / f"{case}.json"
    with tempfile.TemporaryDirectory(prefix="breakpoint-eval-db-") as db, TestClient(
        create_app(Path(db) / "test.sqlite3", llm_client=llm, monid_client=gateway, http_client=http)
    ) as client:
        def post(stage, payload):
            trace.event("stage_start", stage=stage)
            started = time.monotonic()
            r = client.post("/brain/" + stage, json=payload)
            elapsed = round(time.monotonic() - started, 3)
            record["stages"][stage] = {"seconds": elapsed, "http": r.status_code, "response": r.json()}
            write_json(dest, record)
            trace.event("stage_end", stage=stage, seconds=elapsed, status=r.status_code)
            r.raise_for_status()
            return r.json()
        try:
            interpreted = post("interpret", {"question": question, "answer_first": True})
            if "answer" in interpreted:
                record["answer"] = interpreted["answer"]
            elif interpreted["reading"].get("blocking"):
                record["answer"] = {"status": "stopped", "issues": interpreted["reading"].get("issues")}
            else:
                source = post("source", {"question": question, "reading": interpreted["reading"],
                                         "decision_id": interpreted.get("decision_id")})
                record["answer"] = post("answer", {"source_id": source["source_id"]})
        except Exception as exc:
            record["error"] = type(exc).__name__
        record["seconds"] = round(time.monotonic() - trace.start, 3)
        write_json(dest, record)


def summarize(record):
    answer = record.get("answer") or {}
    source = ((record.get("stages") or {}).get("source") or {}).get("response") or {}
    facts = answer.get("facts") or []
    analysis = answer.get("analysis") or {}
    return {
        "case": record["case"], "seconds": record.get("seconds"), "status": answer.get("status") or record.get("error", "unfinished"),
        "route": source.get("route"), "kind": answer.get("kind"),
        "facts_found": sum(f.get("found") is True for f in facts), "facts_requested": len(facts),
        "chart": bool(answer.get("chart")), "findings": len(analysis.get("findings") or []),
        "offers": len(analysis.get("offers") or []), "line": answer.get("line"),
        "source": answer.get("source"), "factual_grade": "manual_review_required",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="Use configured Nebius and free Monid only.")
    p.add_argument("--env-file", type=Path, default=ROOT / ".env")
    p.add_argument("--case", choices=CASES, action="append")
    p.add_argument("--all", action="store_true", help="Run all 20 questions instead of the first 8.")
    p.add_argument("--timeout", type=int, default=100, help="Wall-clock seconds per question (includes process startup).")
    p.add_argument("--out", type=Path, help="New output directory (default private temp directory).")
    p.add_argument("--worker", choices=CASES, help=argparse.SUPPRESS)
    args = p.parse_args()
    if not 15 <= args.timeout <= 180:
        p.error("Timeout must be between 15 and 180 seconds.")
    if args.worker:
        if not args.live or not args.out:
            p.error("Worker requires --live and --out")
        worker(args.worker, args.out, args.env_file)
        return 0
    selected = args.case or (list(CASES) if args.all else CORE)
    if not args.live:
        print("DRY RUN — no provider calls")
        for case in selected:
            print(f"{case}: {CASES[case][0]}")
        return 0
    if not args.env_file.is_file():
        p.error("Missing .env file; specify --env-file.")
    from dotenv import dotenv_values
    config = dotenv_values(args.env_file)
    if not config.get("NEBIUS_API_KEY") or not config.get("MONID_API_KEY"):
        p.error("The selected .env needs NEBIUS_API_KEY and MONID_API_KEY.")
    os.umask(0o077)
    if args.out:
        folder = args.out.resolve()
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    else:
        folder = Path(tempfile.mkdtemp(prefix="breakpoint-facts-eval-"))
    revision = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    print(f"Revision {revision} | {len(selected)} cases | free Monid + Nebius | output {folder}", flush=True)
    summary = []
    for case in dict.fromkeys(selected):
        print(f"\n{case}: {CASES[case][0]}", flush=True)
        started = time.monotonic()
        cmd = [sys.executable, str(Path(__file__).resolve()), "--live", "--worker", case,
               "--env-file", str(args.env_file.resolve()), "--out", str(folder)]
        timed_out = False
        # Do not capture provider debug logs or stack traces containing unknown sensitive details.
        try:
            code = subprocess.run(cmd, timeout=args.timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        except subprocess.TimeoutExpired:
            code, timed_out = 124, True
        dest = folder / f"{case}.json"
        record = read_json(dest) if dest.exists() else {"case": case, "question": CASES[case][0]}
        if timed_out or code:
            record["error"] = "timeout" if timed_out else f"worker_exit_{code}"
            record["seconds"] = round(time.monotonic() - started, 3)
            write_json(dest, record)
        row = summarize(record)
        summary.append(row)
        print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
        write_json(folder / "summary.json", {"revision": revision, "results": summary})
    print(f"\nFinished. Inspect {folder}/summary.json and per-case traces. No automatic factual accuracy claims.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
