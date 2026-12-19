"""One Pulse run, end to end, under a five-minute budget.

Stage 1: read the platforms' trending lists and pick the 2 topics ordinary
people have opinions about. Stage 2: fetch the posts and replies about each,
label them, compute the share in code, and run the claim through Breakpoint's
brain. Every Monid call is logged with its cost; the run stops paying at the
cap. Posts are input only - no post text, quote or username reaches the
output file. A run that finds nothing keeps the last good file.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv

load_dotenv("/opt/stats-workspace/backend/.env")  # keys stay on the box, never printed

from llm.client import Client

from pulse import brain_check
from pulse import fetch_posts
from pulse import topics as topics_mod
from pulse import trends as trends_mod
from pulse.monid_budget import CAP_USD, BudgetExceeded, BudgetMonid
from pulse.posts import Post

VAR = BACKEND / "var"
PULSE_FILE = VAR / "pulse.json"
LOG_FILE = VAR / "pulse.log"

RUN_BUDGET = 300.0    # five minutes, hard
MIN_N = 50            # below this agreement sample the topic is dropped
TARGET_TOPICS = 2
POOL_CAP = 120        # posts labelled per topic: volume, not quality


class RunLog:
    """Every line goes to stdout and is appended to the run log at once."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else LOG_FILE
        self.lines: list[str] = []

    def __call__(self, step: str, detail: str, outcome: str) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"{stamp} {step} | {detail} | {outcome}"
        print(line, flush=True)
        self.lines.append(line)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass  # a broken log must never kill the run


def compute_shares(labels: list[str]) -> tuple[int, int, int, float]:
    """Python computes every number: the model only labels."""
    agree = sum(1 for label in labels if label == "agree")
    disagree = sum(1 for label in labels if label == "disagree")
    n = agree + disagree
    share = agree / n if n else 0.0
    return agree, disagree, n, share


def write_pulse(path: Path, doc: dict) -> None:
    """Atomic: the last good file survives any failure mid-write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def main(*, trends_fn=None, fetch_fn=None, llm=None, brain_fn=None,
         budget=None, pulse_file=None, log_file=None,
         budget_cap: float = CAP_USD) -> int:
    started = time.monotonic()
    deadline = started + RUN_BUDGET
    log = RunLog(log_file)
    pulse_file = Path(pulse_file) if pulse_file else PULSE_FILE
    trends_fn = trends_fn or trends_mod.fetch_trends
    fetch_fn = fetch_fn or fetch_posts.fetch_topic_posts
    brain_fn = brain_fn or brain_check.check
    base_url = os.environ.get("PULSE_BRAIN_URL", "http://127.0.0.1:8500")
    budget = budget if budget is not None else BudgetMonid(log=log, cap=budget_cap)
    client = llm if llm is not None else Client()

    log("run.start", "", "pulse run begins")

    # --- stage 1: what is trending, and what is arguable about it ---------
    try:
        trend_items = trends_fn(budget, log)
    except Exception as exc:
        log("trends", "", f"failed ({type(exc).__name__}: {str(exc)[:120]}); keeping last good file")
        log("run.spent", f"${budget.spent:.4f}", "")
        return 1
    sources = sorted({item.source for item in trend_items})
    log("trends.summary", f"{len(trend_items)} items", ", ".join(sources) or "no sources")
    if not trend_items:
        log("run.result", "", "no trending data this run; keeping last good file")
        return 0

    try:
        picks = topics_mod.pick_topics(client, trend_items)
    except Exception as exc:
        log("topics.pick", "", f"failed ({type(exc).__name__}: {str(exc)[:120]}); keeping last good file")
        return 1
    log("topics.pick", f"{len(picks)} candidates",
        "; ".join(f"{p.topic[:50]} [{p.item[:30]}]" for p in picks))
    if not picks:
        log("run.result", "", "nothing arguable in today's trends; keeping last good file")
        log("run.spent", f"${budget.spent:.4f}", "")
        return 0

    # --- stage 2: what people think, per topic ----------------------------
    kept: list[dict] = []
    budget_hit = False
    for pick in picks:
        if len(kept) >= TARGET_TOPICS:
            break
        if time.monotonic() >= deadline:
            log("run.budget", "", "five-minute budget reached; stopping with what was kept")
            break
        try:
            keywords = topics_mod.keywords_for(client, pick.topic)
        except Exception as exc:
            log("keywords", pick.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
            continue
        try:
            posts = fetch_fn(budget, log, keywords, deadline)
        except BudgetExceeded:
            budget_hit = True
            log("fetch", pick.topic[:40], "budget cap reached; stopping fetches")
            break
        except Exception as exc:
            log("fetch", pick.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
            continue
        log("fetch", pick.topic[:40], f"{len(posts)} posts")
        if len(posts) < MIN_N:
            log("fetch.gate", pick.topic[:40],
                f"only {len(posts)} posts; n>={MIN_N} unreachable; next topic")
            continue

        # The arguing population: replies first (where people take sides),
        # then the search posts, up to the cap.
        replies = [p for p in posts if p.is_reply]
        originals = [p for p in posts if not p.is_reply]
        pool = (replies + originals)[:POOL_CAP]

        try:
            claim = topics_mod.make_claim(client, pick, pool)
        except Exception as exc:
            log("claim", pick.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
            continue
        log("claim", pick.topic[:40], claim.claim[:90])
        labels = topics_mod.label_posts(client, claim.claim, pool, log=log,
                                        topic=pick.topic)
        agree, disagree, n, share = compute_shares(labels)
        log("labels", pick.topic[:40],
            f"agree {agree}, disagree {disagree}, "
            f"unrelated {len(labels) - n}, n {n}")
        if n < MIN_N:
            log("labels.gate", pick.topic[:40], f"n {n} < {MIN_N}; next topic")
            continue
        platforms = sorted({p.platform for p, label in zip(pool, labels)
                            if label in ("agree", "disagree")})

        # The brain decides whether the claim is checkable with real data.
        if time.monotonic() >= deadline:
            log("brain", pick.topic[:40], "budget reached; topic dropped")
            continue
        ok, line, detail = brain_fn(base_url, claim.question)
        log("brain", pick.topic[:40], f"{detail}; kept={ok}")
        if not ok:
            continue
        kept.append({
            "topic": pick.topic,
            "trend_source": pick.source,
            "claim": claim.claim,
            "share_agree": round(share, 4),
            "n": n,
            "platforms": platforms,
            "question": claim.question,
            "answer_line": line,
        })

    if not kept:
        log("run.result", "",
            "0 topics survived the gates; keeping last good file")
        log("run.spent", f"${budget.spent:.4f}", "")
        return 0

    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cost_usd": round(budget.spent, 6),
        "topics": kept,
    }
    write_pulse(pulse_file, doc)
    log("run.result", "", f"{len(kept)} topics written to {pulse_file.name}")
    log("run.spent", f"${budget.spent:.4f}", f"cap ${budget_cap:.2f}")
    log("run.seconds", f"{time.monotonic() - started:.1f}", "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
