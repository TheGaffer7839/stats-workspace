"""One Pulse run, end to end, under a time budget.

General pipeline: stage 1 reads the platforms' trending lists and picks
the topics ordinary people have opinions about; stage 2 fetches the posts
and replies about each, labels them, computes the share in code, and runs
the claim through Breakpoint's brain.

Fixed-topic run (owner's instruction): topics come from a file instead of
the trending data, stage 1 is skipped, and every topic is kept with its
real n and the brain's honest answer - no candidate cycling, no gates
that drop a topic for being thin.

Every Monid call is logged with its cost; the run stops paying at the
cap. Posts are input only - no post text, quote or username reaches the
output file. A run that finds nothing keeps the last good file.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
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
from pulse import dig as dig_mod
from pulse import fetch_posts
from pulse import topics as topics_mod
from pulse import trends as trends_mod
from pulse.monid_budget import CAP_USD, BudgetExceeded, BudgetMonid
from pulse.posts import Post

VAR = BACKEND / "var"
PULSE_FILE = VAR / "pulse.json"
LOG_FILE = VAR / "pulse.log"

RUN_BUDGET = 300.0    # five minutes, hard
FIXED_RUN_BUDGET = 900.0  # the owner's fixed-topic run digs deeper
MIN_N = 50            # general pipeline: below this agreement sample, drop
TARGET_TOPICS = 2
POOL_CAP = 150        # posts labelled per topic: volume, not quality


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


POST_COLUMNS = ["platform", "label", "posted_at", "likes", "comments", "reposts", "views", "post"]


def post_row(p, label: str) -> list:
    """A post as numbers. 'post' is a short one-way hash of its link, only to avoid counting it twice."""
    key = hashlib.sha1(str(p.url or p.text).encode()).hexdigest()[:12]
    return [p.platform, label, p.posted_at, p.likes, p.comments, p.reposts, p.views, key]


def pool_posts(old: dict | None, claim: str, new_rows: list[list]) -> list[list]:
    """Hold the read: for the same claim, posts already counted keep their label and new ones are added.
    A different claim is a different question, so it starts fresh."""
    if not old or old.get("claim") != claim:
        return new_rows
    table = old.get("posts") or {}
    cols = table.get("columns") or []
    if cols[:7] != POST_COLUMNS[:7]:
        return new_rows
    rows = [list(r[:7]) + [r[7] if len(r) > 7 else None] for r in table.get("rows") or [] if isinstance(r, list) and len(r) >= 7]
    seen = {r[7] for r in rows if r[7]}
    return rows + [r for r in new_rows if r[7] not in seen]


def load_existing_topics(path: Path) -> dict:
    """topic -> entry from the current pulse.json; malformed file = empty."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    topics = doc.get("topics") if isinstance(doc, dict) else None
    if not isinstance(topics, list):
        return {}
    return {str(t.get("topic", "")): t for t in topics
            if isinstance(t, dict) and t.get("topic")}


def merge_kept(picks, kept_by_topic: dict, existing_by_topic: dict, log) -> list[dict]:
    """Best-run retention: per topic, the result with the most opinions wins.

    A new entry replaces the stored one only when its n is strictly higher;
    a tie keeps the stored result. A topic whose new attempt produced nothing
    keeps its stored result.
    """
    final: list[dict] = []
    for pick in picks:
        new = kept_by_topic.get(pick.topic)
        old = existing_by_topic.get(pick.topic)
        # A stored predictive claim is not a valid best to keep.
        old_valid = (old is not None
                     and topics_mod.claim_is_checkable_today(str(old.get("claim", ""))))
        old_n = int(old.get("n", 0)) if old_valid else -1
        new_n = int(new.get("n", 0)) if new else -1
        if old is not None and old_valid and old_n >= new_n:
            log("keep.best", pick.topic[:40],
                f"kept stored result n={old_n} over new n={new_n if new else 'none'}")
            final.append(old)
        elif new is not None:
            log("keep.best", pick.topic[:40],
                f"new result n={new_n} replaces stored n={old_n if old else 'none'}")
            final.append(new)
        else:
            log("keep.best", pick.topic[:40], "no result this run; topic absent")
    return final


def pool_cache_path(pick) -> Path:
    """Where a topic's fetched pool is kept for QA and cheap re-runs.

    var/ is gitignored: post text stays on the box, never in the output.
    """
    key = hashlib.sha1(f"{pick.topic}|{pick.source}".encode()).hexdigest()[:10]
    return VAR / f"pulse_pool_{key}.json"


def write_pulse(path: Path, doc: dict) -> None:
    """Atomic: the last good file survives any failure mid-write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def main(*, trends_fn=None, fetch_fn=None, llm=None, brain_fn=None,
         budget=None, pulse_file=None, log_file=None,
         budget_cap: float = CAP_USD,
         topics_override: list[dict] | None = None,
         run_budget: float = RUN_BUDGET,
         keep_all: bool = False) -> int:
    """One run. topics_override skips stage 1 (owner-fixed topics);
    keep_all keeps every topic with its real n and the brain's honest line."""
    started = time.monotonic()
    deadline = started + run_budget
    log = RunLog(log_file)
    pulse_file = Path(pulse_file) if pulse_file else PULSE_FILE
    existing_before = load_existing_topics(pulse_file)
    trends_fn = trends_fn or trends_mod.fetch_trends
    brain_fn = brain_fn or brain_check.check
    base_url = os.environ.get("PULSE_BRAIN_URL", "http://127.0.0.1:8500")
    budget = budget if budget is not None else BudgetMonid(log=log, cap=budget_cap)
    client = llm if llm is not None else Client()

    def fetch(topic_keywords: dict) -> list[Post]:
        if topics_override is not None:
            return dig_mod.dig_topic(budget, log, topic_keywords.get("phrases", []),
                                     topic_keywords.get("hashtags", []), deadline)
        return (fetch_fn or fetch_posts.fetch_topic_posts)(
            budget, log, topic_keywords.get("phrases", []), deadline)

    log("run.start", "", "pulse run begins" + (" (fixed topics)" if topics_override else ""))

    # --- stage 1: what is trending, and what is arguable about it ---------
    if topics_override is not None:
        picks = [topics_mod.TopicPick(topic=str(t.get("topic", "")),
                                      item=str(t.get("item") or t.get("topic", "")),
                                      source=str(t.get("trend_source", "")))
                 for t in topics_override if t.get("topic")]
        log("topics.override", f"{len(picks)} topics",
            "; ".join(p.topic[:50] for p in picks))
    else:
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
    kept_by_topic: dict[str, dict] = {}
    budget_hit = False
    for pick in picks:
        if not keep_all and len(kept_by_topic) >= TARGET_TOPICS:
            break
        if time.monotonic() >= deadline:
            log("run.budget", "", "time budget reached; stopping with what was kept")
            break
        # Fixed-topic runs reuse a cached pool (same topic, same box);
        # the general pipeline always fetches fresh.
        cache = pool_cache_path(pick)
        posts: list[Post] | None = None
        if keep_all and cache.exists():
            try:
                posts = [Post(**row) for row in json.loads(cache.read_text(encoding="utf-8"))]
            except Exception:
                posts = None
            if posts:
                log("fetch.cache", pick.topic[:40], f"{len(posts)} posts (cached pool)")

        if posts is None:
            try:
                keywords = topics_mod.keywords_for(client, pick.topic)
            except Exception as exc:
                log("keywords", pick.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
                continue
            try:
                posts = fetch(keywords)
            except BudgetExceeded:
                budget_hit = True
                log("fetch", pick.topic[:40], "budget cap reached; stopping fetches")
                break
            except Exception as exc:
                log("fetch", pick.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
                continue
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps([dataclasses.asdict(p) for p in posts],
                                            ensure_ascii=False), encoding="utf-8")
            except (OSError, TypeError):
                pass  # the cache is a convenience, never a requirement
        log("fetch", pick.topic[:40], f"{len(posts)} posts")
        if not posts:
            log("fetch.empty", pick.topic[:40],
                "no posts found on any platform; topic dropped")
            continue
        if not keep_all and len(posts) < MIN_N:
            log("fetch.gate", pick.topic[:40],
                f"only {len(posts)} posts; n>={MIN_N} unreachable; next topic")
            continue

        # The arguing population: replies first (where people take sides),
        # then the search posts, up to the cap.
        replies = [p for p in posts if p.is_reply]
        originals = [p for p in posts if not p.is_reply]
        pool = (replies + originals)[:POOL_CAP]

        try:
            claim = topics_mod.make_claim(client, pick, pool, log=log)
        except Exception as exc:
            log("claim", pick.topic[:40],
                f"failed ({type(exc).__name__}); keeping any stored best")
            continue
        log("claim", pick.topic[:40], claim.claim[:90])

        labels = topics_mod.label_posts(client, claim.claim, pool, log=log,
                                        topic=pick.topic)
        agree, disagree, n, share = compute_shares(labels)
        log("labels", pick.topic[:40],
            f"agree {agree}, disagree {disagree}, "
            f"unrelated {len(labels) - n}, n {n}")
        if n < MIN_N and not keep_all:
            log("labels.gate", pick.topic[:40], f"n {n} < {MIN_N}; next topic")
            continue

        platforms = sorted({p.platform for p, label in zip(pool, labels)
                            if label in ("agree", "disagree")})

        # The brain decides whether the claim is checkable with real data.
        # Fixed-topic runs keep the topic whatever the brain says, with the
        # brain's honest line as the answer; the general pipeline drops it.
        if time.monotonic() >= deadline and not keep_all:
            log("brain", pick.topic[:40], "budget reached; topic dropped")
            continue
        ok, line, detail = brain_fn(base_url, claim.question)
        log("brain", pick.topic[:40], f"{detail}; kept={ok or keep_all}")
        if not ok and not keep_all:
            continue
        if keep_all and n < MIN_N:
            log("keep.below-target", pick.topic[:40],
                f"n {n} < {MIN_N}; kept with the real number")
        # Every labelled post as numbers only, for Breakpoint's own analysis. Posts are input only: no text,
        # author or link is kept. The same claim keeps every post counted before, so one run nudges the share.
        rows = pool_posts(existing_before.get(pick.topic), claim.claim,
                          [post_row(p, label) for p, label in zip(pool, labels) if label in ("agree", "disagree")])
        agree, n = sum(1 for r in rows if r[1] == "agree"), len(rows)
        share = agree / n if n else 0.0
        platforms = sorted({r[0] for r in rows})
        kept_by_topic[pick.topic] = {
            "topic": pick.topic,
            "trend_source": pick.source,
            "claim": claim.claim,
            "share_agree": round(share, 4),
            "n": n,
            "platforms": platforms,
            "question": claim.question,
            "answer_line": line,
            "posts": {"columns": POST_COLUMNS, "rows": rows},
        }

    existing = load_existing_topics(pulse_file)
    final = merge_kept(picks, kept_by_topic, existing, log)

    if not final:
        log("run.result", "",
            "0 topics survived; keeping last good file")
        log("run.spent", f"${budget.spent:.4f}", "")
        return 0

    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cost_usd": round(budget.spent, 6),
        "topics": final,
    }
    write_pulse(pulse_file, doc)
    log("run.result", "", f"{len(final)} topics written to {pulse_file.name}")
    log("run.spent", f"${budget.spent:.4f}", f"cap ${budget_cap:.2f}")
    log("run.seconds", f"{time.monotonic() - started:.1f}", "")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="One Pulse run.")
    parser.add_argument("--topics-file", default=None,
                        help="JSON file of owner-fixed topics; skips stage 1")
    parser.add_argument("--run-budget", type=float, default=RUN_BUDGET,
                        help="seconds the run may take (default 300)")
    parser.add_argument("--keep-all", action="store_true",
                        help="keep every topic with its real n and the brain's honest line")
    parser.add_argument("--cap", type=float, default=CAP_USD,
                        help="per-run paid budget in dollars (default 0.10)")
    args = parser.parse_args()

    topics_override = None
    if args.topics_file:
        topics_override = json.loads(Path(args.topics_file).read_text(encoding="utf-8"))

    raise SystemExit(main(topics_override=topics_override,
                          run_budget=args.run_budget,
                          keep_all=args.keep_all,
                          budget_cap=args.cap))
