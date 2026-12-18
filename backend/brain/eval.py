"""End-to-end self-test on the fresh question set (eval_questions.json).

Runs every question through the real HTTP steps with the live model and live
sources: /brain/interpret returns a direct answer or leads to /brain/source and /brain/answer. For analysis
answers the existing /catalogue/fetch or /evidence/import -> /datasets/{id}/answer.

Usage (from backend/):  .venv/bin/python -m brain.eval [ids...]
Writes var/brain_eval.json. Never prints keys.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
BLOCKS = {"nonexistent": {"nonexistent", "impossible", "premise"}, "impossible": {"impossible", "nonexistent"},
          "forecast": {"forecast", "impossible"}}


def judge_reading(q: dict, reading: dict) -> dict:
    kinds = {i["kind"] for i in reading["issues"]}
    if q["flag"] == "none":
        flag_ok = not reading["blocking"]
    elif q["flag"] == "typo":
        flag_ok = "typo" in kinds
    else:
        flag_ok = bool(kinds & BLOCKS[q["flag"]])
    area_ok = reading["category"] == q["area"]
    depth_ok = reading["depth"] == q["depth"] or q["flag"] in BLOCKS
    return {"area": area_ok, "depth": depth_ok, "flag": flag_ok, "all": area_ok and depth_ok and flag_ok}


def run_one(client, q: dict, previous: dict | None) -> dict:
    out = {"id": q["id"], "question": q["question"], "expected": {k: q[k] for k in ("area", "depth", "flag")}}
    t0 = time.time()
    r = client.post("/brain/interpret", json={"question": q["question"], **({"previous": previous} if previous else {})})
    if r.status_code != 200:
        out.update(error=f"interpret {r.status_code}: {r.text[:200]}", seconds=round(time.time() - t0, 1))
        return out
    first = r.json()
    if "answer" in first:
        a = first["answer"]
        out.update(route=a["kind"], answer=a, answered=a["kind"] != "clarify",
                   sourced=bool(a.get("source")), reading_json={"question":q["question"]},
                   seconds=round(time.time() - t0, 1))
        return out
    reading = first["reading"]
    out["reading"] = {k: reading[k] for k in ("restatement", "category", "depth", "comparison", "shape", "measure")}
    out["reading"]["time"] = reading["time"]["chosen"]
    out["reading"]["issues"] = [f"{i['kind']}: {i['message']}" for i in reading["issues"]]
    out["judged"] = judge_reading(q, reading)
    s = client.post("/brain/source", json={"question": q["question"], "reading": reading, "decision_id": first["decision_id"]}).json()
    out["route"] = s.get("route")
    out["tried"] = s.get("tried")
    if s.get("catalogue"):
        out["catalogue"] = {k: s["catalogue"][k] for k in ("entry_id", "params", "measure_column", "covers")}
    if s.get("web"):
        out["web"] = [{"title": c["title"], "url": c["url"], "score": c["score"], "columns": c["columns"][:6]}
                      for c in s["web"]["candidates"][:2]]
    blocked = reading["blocking"]
    out["sourced"] = (s.get("route") == "missing") if blocked else s.get("route") in ("catalogue", "web", "estimate")
    a = client.post("/brain/answer", json={"source_id": s["source_id"]}).json()
    out["answer"] = {k: a.get(k) for k in ("status", "line", "evidence", "caveats")}
    out["answer"]["source"] = (a.get("source") or {}).get("name")
    out["answer"]["offers"] = [o["question"] for o in a.get("offers") or []]
    if a.get("status") == "analysis":
        nxt = a["next"]
        if nxt["kind"] == "catalogue":
            f = client.post("/catalogue/fetch", json={"entry_id": nxt["entry_id"], "params": nxt["params"],
                                                      **({"numeric": nxt["numeric"]} if nxt.get("numeric") else {})})
        else:
            f = client.post("/evidence/import", json={"preview_id": nxt["preview_id"]})
        if f.status_code == 200:
            ds = f.json()["dataset_id"]
            ans = client.post(f"/datasets/{ds}/answer", json={"question": q["question"]}).json()
            out["analysis"] = {"status": ans.get("status"), "headline": ans.get("headline")}
            out["answered"] = ans.get("status") == "answered"
        else:
            out["analysis"] = {"status": f"fetch {f.status_code}", "headline": f.text[:200]}
            out["answered"] = False
    elif blocked:
        out["answered"] = a.get("status") == "missing" and bool(a.get("line"))
    else:
        out["answered"] = a.get("status") == "answered"
    out["seconds"] = round(time.time() - t0, 1)
    out["reading_json"] = reading
    return out


def safe(client, q, previous):
    try:
        return run_one(client, q, previous)
    except Exception as exc:  # record, keep going
        import traceback
        return {"id": q["id"], "question": q["question"], "error": repr(exc)[:300],
                "trace": traceback.format_exc()[-1500:]}


def main(ids: list[str]) -> None:
    load_dotenv(HERE.parent / ".env")
    from fastapi.testclient import TestClient
    from api import create_app

    questions = json.loads((HERE / "eval_questions.json").read_text())["questions"]
    chosen = [q for q in questions if not ids or q["id"] in ids or q.get("follows") in ids]
    Path("var").mkdir(exist_ok=True)
    client = TestClient(create_app("var/brain_eval.sqlite3"))
    first = [q for q in chosen if "follows" not in q]
    results = {}
    with ThreadPoolExecutor(4) as pool:
        for res in pool.map(lambda q: safe(client, q, None), first):
            results[res["id"]] = res
            print(res["id"], res.get("judged", {}).get("all"), res.get("route"), res.get("answered"),
                  res.get("seconds"), flush=True)
    for q in chosen:
        if "follows" in q:
            prev = results.get(q["follows"], {}).get("reading_json")
            prev = dict(prev, question=next(x["question"] for x in questions if x["id"] == q["follows"])) if prev else None
            res = safe(client, q, prev)
            results[res["id"]] = res
            print(res["id"], res.get("judged", {}).get("all"), res.get("route"), res.get("answered"),
                  res.get("seconds"), flush=True)
    rows = [results[q["id"]] for q in chosen if q["id"] in results]
    for r in rows:
        r.pop("reading_json", None)
    n = len(rows)
    summary = {
        "questions": n,
        "direct": sum(r.get("route") in ("fact", "compute", "clarify") for r in rows),
        "readings_judged": sum("judged" in r for r in rows),
        "interpretation": sum(1 for r in rows if r.get("judged", {}).get("all")),
        "area": sum(1 for r in rows if r.get("judged", {}).get("area")),
        "depth": sum(1 for r in rows if r.get("judged", {}).get("depth")),
        "flags": sum(1 for r in rows if r.get("judged", {}).get("flag")),
        "sourced": sum(1 for r in rows if r.get("sourced")),
        "answered": sum(1 for r in rows if r.get("answered")),
        "median_seconds": sorted(r.get("seconds", 0) for r in rows)[n // 2] if n else 0,
    }
    Path("var/brain_eval.json").write_text(json.dumps({"summary": summary, "results": rows}, indent=1))
    print(json.dumps(summary))


if __name__ == "__main__":
    main(sys.argv[1:])
