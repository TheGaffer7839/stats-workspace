"""One Pulse run, end to end, under a five-minute budget.

firehose -> threads -> topics from the posts -> claims -> volume ->
labels (Python computes every share) -> brain check -> var/pulse.json.

Posts are input only: no post text, quote or username ever reaches the
output file. A run that finds nothing keeps the last good file and says
so plainly in the log.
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
from pulse import topics as topics_mod
from pulse.firehose import Firehose, Post, firehose
from pulse.firehose import x_post as _x_post
from pulse.monid_social import SocialMonid

VAR = BACKEND / "var"
PULSE_FILE = VAR / "pulse.json"
LOG_FILE = VAR / "pulse.log"

RUN_BUDGET = 300.0    # five minutes, hard
MIN_N = 50            # below this agreement sample the topic is dropped
TARGET_TOPICS = 2
CANDIDATE_TOPICS = 3  # try extra topics in case some fail the gates
POOL_CAP = 100        # posts labelled per topic: volume, not quality
UNIT_CAP = 90         # posts the topic finder reads (prompt size is bounded)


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


def _flatten(fire: Firehose) -> list[tuple[Post, int]]:
    """Every fetched unit with text, deduped, tagged with its thread index
    (-1 for top-level posts). Threads matter: the people arguing are the
    replies under one post, so a topic's pool must keep its thread intact."""
    units: list[tuple[Post, int]] = []
    seen: set[tuple[str, str]] = set()

    def add(post: Post, thread_index: int) -> None:
        key = (post.url, post.text[:80])
        if post.text.strip() and key not in seen:
            seen.add(key)
            units.append((post, thread_index))

    for post in fire.posts:
        add(post, -1)
    for index, thread in enumerate(fire.threads):
        for reply in thread.replies:
            add(reply, index)
    return units


def _discovery_view(units: list[tuple[Post, int]], cap: int) -> list[tuple[Post, int]]:
    """Spread the reading cap across threads: top-level posts first, then
    replies round-robin, so no argumentative thread is invisible."""
    top = [u for u in units if u[1] == -1]
    by_thread: dict[int, list] = {}
    for unit in units:
        if unit[1] >= 0:
            by_thread.setdefault(unit[1], []).append(unit)
    view = list(top)
    queues = [list(items) for _, items in sorted(by_thread.items())]
    while len(view) < cap and any(queues):
        for queue in queues:
            if queue and len(view) < cap:
                view.append(queue.pop(0))
    return view[:cap]


def _pool(expansion: list[Post], evidence: list[Post], units: list[tuple[Post, int]],
          evidence_threads: set[int]) -> list[Post]:
    """Volume for one topic: the evidence, then every reply from the threads
    the evidence came from (the arguing population), then expansion posts,
    then the rest - up to the cap. Thread-mates of evidence are topic-derived
    structure, never a seeded list; expansion posts come last because cached
    search results are the least likely to take a position."""
    pool: list[Post] = []
    seen: set[tuple[str, str]] = set()

    def take(items) -> bool:
        for post, _thread_index in items:
            key = (post.url, post.text[:80])
            if not post.text.strip() or key in seen:
                continue
            seen.add(key)
            pool.append(post)
            if len(pool) >= POOL_CAP:
                return True
        return False

    same_thread = [u for u in units if u[1] in evidence_threads]
    rest = [u for u in units if u[1] not in evidence_threads]
    take([(p, -1) for p in evidence])
    take(same_thread)
    take([(p, -1) for p in expansion])
    take(rest)
    return pool


def write_pulse(path: Path, doc: dict) -> None:
    """Atomic: the last good file survives any failure mid-write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def main(*, firehose_fn=None, llm=None, brain_fn=None, social=None,
         pulse_file=None, log_file=None, budget: float = RUN_BUDGET) -> int:
    started = time.monotonic()
    deadline = started + budget
    log = RunLog(log_file)
    pulse_file = Path(pulse_file) if pulse_file else PULSE_FILE
    firehose_fn = firehose_fn or firehose
    brain_fn = brain_fn or brain_check.check
    base_url = os.environ.get("PULSE_BRAIN_URL", "http://127.0.0.1:8500")
    social = social if social is not None else SocialMonid(log=log)
    client = llm if llm is not None else Client()

    log("run.start", "", "pulse run begins")
    try:
        fire = firehose_fn(social, log, deadline)
    except Exception as exc:
        log("run.firehose", "", f"failed ({type(exc).__name__}: {exc}); keeping last good file")
        log("run.spent", f"${social.spent:g}", "")
        return 1

    all_units = _flatten(fire)
    view = _discovery_view(all_units, UNIT_CAP)
    units = [post for post, _ in view]
    log("firehose.summary", f"{len(fire.posts)} posts, {len(fire.threads)} threads",
        "; ".join(fire.notes) or "no notes")

    # --- topics from the posts themselves ----------------------------------
    try:
        found = topics_mod.discover_topics(client, units)
    except Exception as exc:
        log("topics.discover", "", f"failed ({type(exc).__name__}: {str(exc)[:160]}); keeping last good file")
        return 1
    log("topics.discover", f"{len(found)} discussions found",
        "; ".join(f"{t.topic} (evidence {len(t.evidence)})" for t in found[:4]))
    if not found:
        log("run.result", "", "no clear disagreement in this firehose; keeping last good file")
        return 0

    kept: list[dict] = []
    for topic in found[:CANDIDATE_TOPICS]:
        if len(kept) >= TARGET_TOPICS:
            break
        if time.monotonic() >= deadline:
            log("run.budget", "", "five-minute budget reached; stopping with what was kept")
            break
        try:
            claim = topics_mod.make_claim(client, topic, units)
        except Exception as exc:
            log("topics.claim", topic.topic[:40], f"failed ({type(exc).__name__}); topic dropped")
            continue
        log("topics.claim", topic.topic[:40], claim.claim[:90])

        # Volume: more posts on the topic, queries derived from the topic
        # itself at runtime - never from a list the pipeline holds.
        expansion: list[Post] = []
        try:
            for query in topics_mod.expansion_queries(client, claim.claim)[:3]:
                if time.monotonic() >= deadline:
                    break
                out = social.run("/free/x/search", {"query": query, "limit": 10}, deadline)
                items = out.get("posts") or []
                expansion.extend(_x_post(item) for item in items if isinstance(item, dict))
                log("volume.expand", query[:60], f"{len(items)} posts")
        except Exception as exc:
            log("volume.expand", topic.topic[:40], f"failed ({exc}); continuing with fetched posts")

        evidence_view = [view[i] for i in topic.evidence if 0 <= i < len(view)]
        evidence = [post for post, _ in evidence_view]
        evidence_threads = {index for _, index in evidence_view if index >= 0}
        pool = _pool(expansion, evidence, all_units, evidence_threads)
        labels = topics_mod.label_posts(client, claim.claim, pool, log=log,
                                        topic=topic.topic)
        agree, disagree, n, share = compute_shares(labels)
        log("labels", topic.topic[:40],
            f"agree {agree}, disagree {disagree}, "
            f"unrelated {len(labels) - n}, n {n}")
        if n < MIN_N:
            log("labels.gate", topic.topic[:40], f"n {n} < {MIN_N}; topic dropped")
            continue
        platforms = sorted({p.platform for p, label in zip(pool, labels)
                            if label in ("agree", "disagree")})

        # The brain decides whether the claim is checkable with real data.
        if time.monotonic() >= deadline:
            log("brain", topic.topic[:40], "budget reached; topic dropped")
            continue
        ok, line, detail = brain_fn(base_url, claim.question)
        log("brain", topic.topic[:40], f"{detail}; kept={ok}")
        if not ok:
            continue
        kept.append({
            "topic": topic.topic,
            "claim": claim.claim,
            "share_agree": round(share, 4),
            "n": n,
            "platforms": platforms,
            "answer_line": line,
            "question": claim.question,
        })

    if not kept:
        log("run.result", "",
            f"0 topics survived the gates; keeping last good file")
        log("run.spent", f"${social.spent:g}", "")
        return 0

    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "topics": kept,
    }
    write_pulse(pulse_file, doc)
    log("run.result", "", f"{len(kept)} topics written to {pulse_file.name}")
    log("run.spent", f"${social.spent:g}", "Monid receipts all zero")
    log("run.seconds", f"{time.monotonic() - started:.1f}", "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
