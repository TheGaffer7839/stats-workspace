"""Pipeline tests: two-stage Pulse with fakes for trends, fetch, LLM, brain.
Offline - no network, no money."""
from __future__ import annotations

import json

import pytest

import pulse.topics as tm
from pulse import brain_check
from pulse import dig as dig_mod
from pulse import job
from pulse.monid_budget import BudgetExceeded
from pulse.posts import Post
from pulse.topics import ClaimForm, KeywordSet, Label, TopicPick, TopicPicks
from pulse.trends import TrendItem


# ------------------------------------------------------------------ shares

def test_compute_shares_is_pure_arithmetic():
    assert job.compute_shares(["agree"] * 30 + ["disagree"] * 10 + ["unrelated"]) == (30, 10, 40, 0.75)
    assert job.compute_shares([]) == (0, 0, 0, 0.0)
    assert job.compute_shares(["disagree", "disagree"]) == (0, 2, 2, 0.0)


# ------------------------------------------------------------------- fakes

class FakeBudget:
    def __init__(self, spent=0.0):
        self.spent = spent
        self.calls: list[tuple] = []

    def run(self, provider, endpoint, inputs, where=None):
        self.calls.append((provider, endpoint))
        return {}


def make_units(n: int) -> list[Post]:
    return [Post(platform="x", url=f"https://x.com/u/status/{i}",
                 text=f"post number {i} about the discussion") for i in range(n)]


IOWA = TrendItem(source="x-trends", name="Iowa", detail="", provider="p", endpoint="e")
TAG = TrendItem(source="threads-trending", name="#GSvALN", detail="", provider="p", endpoint="e")


class PipelineFakes:
    """One patch point for every LLM call: pulse.topics.structured."""

    def __init__(self, picks, label_plan):
        self.picks = picks
        self.label_plan = label_plan  # topic -> (agree, disagree)
        self.budgets: dict[str, list[int]] = {}

    def __call__(self, client, model, instruction, payload):
        if model is tm.TopicPicks:
            return model(picks=list(self.picks))
        if model is tm.KeywordSet:
            return model(phrases=["kw about the topic"], hashtags=["#tag"])
        if model is tm.ClaimForm:
            return model(claim=f"Claim about {payload['topic']}",
                         question=f"Do most people agree that {payload['topic']}?")
        if model is tm.LabelBatch:
            claim = payload["claim"]
            topic = payload.get("topic", "")
            agree_budget, disagree_budget = self.label_plan.get(
                topic, self.label_plan.get("*", (40, 20)))
            spent = self.budgets.setdefault(claim, [0, 0])
            labels = []
            for _ in payload["posts"]:
                if spent[0] < agree_budget:
                    labels.append("agree")
                    spent[0] += 1
                elif spent[1] < disagree_budget:
                    labels.append("disagree")
                    spent[1] += 1
                else:
                    labels.append("unrelated")
            return model(labels=[Label(i=index, label=label)
                                 for index, label in enumerate(labels)])
        raise AssertionError(f"unexpected model {model}")


def run_pipeline(tmp_path, *, picks, label_plan=None, n_posts=80, brain_ok=True,
                 trends_items=(IOWA, TAG), fetch_raises=None):
    pulse_file = tmp_path / "pulse.json"
    log_file = tmp_path / "pulse.log"
    fakes = PipelineFakes(picks, label_plan or {"*": (40, 20)})
    budget = FakeBudget(spent=0.003)
    brain_calls = []

    def fake_brain(base_url, question, timeout=100.0):
        if brain_ok:
            brain_calls.append(question)
            return True, "400 of 500 agree", "answered with data rows"
        return False, "", "brain status 'no_answer'"

    def fake_fetch(budget_arg, log, keywords, deadline):
        if fetch_raises:
            raise fetch_raises
        return make_units(n_posts)

    original = tm.structured
    tm.structured = fakes
    try:
        code = job.main(trends_fn=lambda b, log: list(trends_items),
                        fetch_fn=fake_fetch, llm=object(), brain_fn=fake_brain,
                        budget=budget, pulse_file=pulse_file, log_file=log_file)
    finally:
        tm.structured = original
    doc = json.loads(pulse_file.read_text()) if pulse_file.exists() else None
    log_text = log_file.read_text() if log_file.exists() else ""
    return code, doc, log_text, brain_calls


# ---------------------------------------------------------------- pipeline

def test_pipeline_keeps_two_topics_with_correct_schema(tmp_path):
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa"),
             TopicPick(topic="Discussion about the match hashtag", item="#GSvALN")]
    code, doc, log_text, brain_calls = run_pipeline(tmp_path, picks=picks)
    assert code == 0
    assert doc is not None
    assert set(doc) == {"generated_at", "cost_usd", "topics"}
    assert doc["cost_usd"] == 0.003
    assert len(doc["topics"]) == 2
    for topic in doc["topics"]:
        assert set(topic) == {"topic", "trend_source", "claim", "share_agree",
                              "n", "platforms", "question", "answer_line", "posts"}
        assert topic["n"] == 60
        assert len(topic["posts"]["rows"]) == 60
        assert not {"text", "author", "url"} & set(topic["posts"]["columns"])
        assert topic["share_agree"] == pytest.approx(round(40 / 60, 4))
        assert topic["platforms"] == ["x"]
        assert topic["trend_source"] in ("x-trends", "threads-trending")
        assert "post number" not in json.dumps(topic)  # no post text in the output
    # trend_source is grounded in the data, not the model
    sources = {topic["trend_source"] for topic in doc["topics"]}
    assert sources == {"x-trends", "threads-trending"}
    assert len(brain_calls) == 2


def test_pipeline_moves_to_next_topic_below_min_n(tmp_path):
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa"),
             TopicPick(topic="Discussion about the match hashtag", item="#GSvALN")]
    plan = {"Discussion about Iowa": (20, 20), "Discussion about the match hashtag": (40, 20)}
    code, doc, log_text, _ = run_pipeline(tmp_path, picks=picks, label_plan=plan)
    assert code == 0
    assert doc is not None
    assert [topic["topic"] for topic in doc["topics"]] == ["Discussion about the match hashtag"]
    assert "n 40 < 50" in log_text


def test_pipeline_drops_when_brain_cannot_check(tmp_path):
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa")]
    code, doc, log_text, brain_calls = run_pipeline(tmp_path, picks=picks, brain_ok=False)
    assert code == 0
    assert doc is None
    assert "kept=False" in log_text
    assert "keeping last good file" in log_text


def test_pipeline_keeps_last_good_file_when_no_trends(tmp_path):
    pulse_file = tmp_path / "pulse.json"
    pulse_file.write_text(json.dumps({"generated_at": "old", "topics": [{"topic": "old"}]}))
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa")]
    code, doc, log_text, _ = run_pipeline(tmp_path, picks=picks, trends_items=())
    assert code == 0
    assert json.loads(pulse_file.read_text())["generated_at"] == "old"
    assert "no trending data" in log_text


def test_pipeline_stops_paying_when_cap_is_hit(tmp_path):
    pulse_file = tmp_path / "pulse.json"
    pulse_file.write_text(json.dumps({"generated_at": "old", "topics": []}))
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa")]
    code, doc, log_text, _ = run_pipeline(tmp_path, picks=picks,
                                          fetch_raises=BudgetExceeded("cap"))
    assert code == 0
    assert json.loads(pulse_file.read_text())["generated_at"] == "old"
    assert "budget cap reached" in log_text


def test_pipeline_fetch_gate_skips_thin_topics(tmp_path):
    picks = [TopicPick(topic="Discussion about Iowa", item="Iowa"),
             TopicPick(topic="Discussion about the match hashtag", item="#GSvALN")]
    code, doc, log_text, _ = run_pipeline(tmp_path, picks=picks, n_posts=30)
    assert code == 0
    # 30 posts < MIN_N: no labeling, no brain, nothing kept
    assert doc is None
    assert "unreachable" in log_text


def test_unlabeled_posts_are_unrelated_not_repaired(monkeypatch):
    # The model labels only some indices: the rest stay unrelated, logged.
    def fake_structured(client, model, instruction, payload):
        labels = [Label(i=0, label="agree"), Label(i=2, label="disagree")]
        return model(labels=labels)

    original = tm.structured
    tm.structured = fake_structured
    try:
        log_lines = []
        labels = tm.label_posts(object(), "claim", make_units(3), batch_size=10,
                                log=lambda step, detail, outcome: log_lines.append(outcome))
        assert labels == ["agree", "unrelated", "disagree"]
        assert any("unlabeled" in line for line in log_lines)
    finally:
        tm.structured = original


def test_fixed_topics_keep_all_with_real_n_and_honest_line(tmp_path, monkeypatch):
    # Owner-fixed topics: stage 1 skipped, no cycling, every topic kept
    # with its real n and the brain's honest line when it cannot check.
    topics = [{"topic": "Topic one", "trend_source": "tiktok"},
              {"topic": "Topic two", "trend_source": "threads"},
              {"topic": "Topic three", "trend_source": "threads"}]
    pulse_file = tmp_path / "pulse.json"
    log_file = tmp_path / "pulse.log"
    fakes = PipelineFakes(picks=[], label_plan={"*": (20, 10)})
    budget = FakeBudget(spent=0.004)

    def fake_brain(base_url, question, timeout=100.0):
        return False, "I could not find a published statistic for this.", "brain status 'missing'"

    def never_trends(budget_arg, log):
        raise AssertionError("stage 1 must not run for fixed topics")

    monkeypatch.setattr(dig_mod, "dig_topic",
                        lambda b, l, ph, ht, dl: make_units(80))

    original = tm.structured
    tm.structured = fakes
    try:
        code = job.main(trends_fn=never_trends, llm=object(), brain_fn=fake_brain,
                        budget=budget, pulse_file=pulse_file, log_file=log_file,
                        topics_override=topics, keep_all=True)
    finally:
        tm.structured = original
    doc = json.loads(pulse_file.read_text())
    assert code == 0
    assert len(doc["topics"]) == 3
    for topic in doc["topics"]:
        assert topic["n"] == 30          # real n, below target, kept anyway
        assert topic["share_agree"] == pytest.approx(round(20 / 30, 4))
        assert topic["answer_line"] == "I could not find a published statistic for this."
        assert "kw about the topic" not in json.dumps(topic)  # no post text out
    assert doc["topics"][0]["trend_source"] == "tiktok"
    assert doc["topics"][1]["trend_source"] == "threads"


def test_claim_is_checkable_today():
    from pulse.topics import claim_is_checkable_today
    assert claim_is_checkable_today("Human error is the leading cause of air traffic incidents.")
    assert claim_is_checkable_today("Superhero movie fatigue is not real among audiences.")
    assert claim_is_checkable_today("Cervical cancer rates have fallen since vaccination began.")
    assert not claim_is_checkable_today("AI will ultimately reduce aviation accidents.")
    assert not claim_is_checkable_today("AI-powered ATC would be safer than human control.")
    assert not claim_is_checkable_today("Automation will be trusted in the future.")
    assert not claim_is_checkable_today("")


def test_make_claim_retries_predictive_draws(monkeypatch):
    calls = {"n": 0}

    def fake_structured(client, model, instruction, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            assert "correction" not in payload
            return model(claim="AI air traffic control will be safer.",
                         question="What is the rate of AI-ATC accidents?")
        assert "correction" in payload and "prediction" in payload["correction"]
        return model(claim="Human error causes most air traffic incidents.",
                     question="What is the main cause of air traffic incidents?")

    monkeypatch.setattr(tm, "structured", fake_structured)
    pick = TopicPick(topic="AI in air traffic", item="FAA", source="threads")
    result = tm.make_claim(object(), pick, make_units(5))
    assert calls["n"] == 2
    assert "Human error" in result.claim


def test_make_claim_gives_up_after_three_predictions(monkeypatch):
    def fake_structured(client, model, instruction, payload):
        return model(claim="This will change everything.",
                     question="What is the trend?")

    monkeypatch.setattr(tm, "structured", fake_structured)
    pick = TopicPick(topic="AI in air traffic", item="FAA", source="threads")
    with pytest.raises(ValueError):
        tm.make_claim(object(), pick, make_units(5), max_attempts=3)


def test_merge_rejects_stored_predictive_claim():
    from pulse.job import merge_kept
    pick = TopicPick(topic="AI in air traffic", item="FAA", source="threads")
    stored = {"topic": "AI in air traffic", "n": 100,
              "claim": "AI will ultimately be safer than humans."}
    new = {"topic": "AI in air traffic", "n": 10,
           "claim": "Human error causes most air traffic incidents."}
    final = merge_kept([pick], {"AI in air traffic": new},
                       {"AI in air traffic": stored}, lambda s, d, o: None)
    assert final == [new]  # stored n=100 but predictive: not a valid best


def test_merge_keeps_higher_n_per_topic():
    from pulse.job import merge_kept
    picks = [TopicPick(topic="Topic A", item="A", source="x"),
             TopicPick(topic="Topic B", item="B", source="x"),
             TopicPick(topic="Topic C", item="C", source="x")]
    ok = "Something measurable is happening now."
    kept = {"Topic A": {"topic": "Topic A", "n": 30, "claim": ok},   # new lower -> stored wins
            "Topic B": {"topic": "Topic B", "n": 60, "claim": ok},   # new higher -> new wins
            "Topic C": {"topic": "Topic C", "n": 40, "claim": ok}}   # tie -> stored wins
    existing = {"Topic A": {"topic": "Topic A", "n": 50, "claim": ok},
                "Topic B": {"topic": "Topic B", "n": 20, "claim": ok},
                "Topic C": {"topic": "Topic C", "n": 40, "claim": ok}}
    log_lines = []
    final = merge_kept(picks, kept, existing,
                       lambda s, d, o: log_lines.append(o))
    by_topic = {t["topic"]: t["n"] for t in final}
    assert by_topic == {"Topic A": 50, "Topic B": 60, "Topic C": 40}
    assert any("kept stored" in line for line in log_lines)


def test_merge_keeps_stored_when_new_attempt_failed():
    from pulse.job import merge_kept
    pick = TopicPick(topic="Topic A", item="A", source="x")
    existing = {"Topic A": {"topic": "Topic A", "n": 50,
                            "claim": "Something measurable is happening now."}}
    final = merge_kept([pick], {}, existing, lambda s, d, o: None)
    assert final == [existing["Topic A"]]


def test_merge_absent_when_nothing_valid():
    from pulse.job import merge_kept
    pick = TopicPick(topic="Topic A", item="A", source="x")
    final = merge_kept([pick], {}, {}, lambda s, d, o: None)
    assert final == []


def test_fixed_run_reuses_cached_pool(tmp_path, monkeypatch):
    # keep_all runs reuse a cached pool for the same topic; the general
    # pipeline always fetches fresh.
    import dataclasses as dc
    from pulse.posts import Post
    topics = [{"topic": "Cached topic", "trend_source": "x-trends"}]
    pulse_file = tmp_path / "pulse.json"
    fakes = PipelineFakes(picks=[], label_plan={"*": (30, 20)})
    budget = FakeBudget(spent=0.0)

    def fail_dig(b, l, ph, ht, dl):
        raise AssertionError("cached pool must skip digging")

    monkeypatch.setattr(dig_mod, "dig_topic", fail_dig)
    monkeypatch.setattr(job, "VAR", tmp_path)
    pick = TopicPick(topic="Cached topic", item="Cached topic", source="x-trends")
    cache = job.pool_cache_path(pick)
    cache.write_text(json.dumps([dc.asdict(p) for p in make_units(80)]))

    original = tm.structured
    tm.structured = fakes
    try:
        code = job.main(llm=object(),
                        brain_fn=lambda u, q, timeout=100.0: (True, "400 of 500", "rows"),
                        budget=budget, pulse_file=pulse_file, log_file=tmp_path / "l.log",
                        topics_override=topics, keep_all=True)
    finally:
        tm.structured = original
    assert code == 0
    doc = json.loads(pulse_file.read_text())
    assert doc["topics"][0]["n"] == 50  # 30 agree + 20 disagree from the cache


def test_general_pipeline_ignores_pool_cache(tmp_path, monkeypatch):
    import dataclasses as dc
    from pulse.posts import Post
    monkeypatch.setattr(job, "VAR", tmp_path)
    pick = TopicPick(topic="Fresh topic", item="Iowa", source="x-trends")
    cache = job.pool_cache_path(pick)
    cache.write_text(json.dumps([dc.asdict(p) for p in make_units(80)]))

    calls = []

    def fake_fetch(budget_arg, log, keywords, deadline):
        calls.append(keywords)
        return make_units(80)

    picks = [TopicPick(topic="Fresh topic", item="Iowa", source="x-trends")]
    fakes = PipelineFakes(picks, {"*": (30, 20)})
    original = tm.structured
    tm.structured = fakes
    try:
        code = job.main(trends_fn=lambda b, log: [IOWA], fetch_fn=fake_fetch, llm=object(),
                        brain_fn=lambda u, q, timeout=100.0: (True, "x", "rows"),
                        budget=FakeBudget(), pulse_file=tmp_path / "p.json",
                        log_file=tmp_path / "l.log")
    finally:
        tm.structured = original
    assert code == 0
    assert calls, "general pipeline must fetch, not read the cache"


def test_brain_returns_honest_line_when_missing(monkeypatch):
    def fake_post(base_url, path, payload, timeout):
        if path == "/brain/interpret":
            return {"decision_id": "d1", "reading": {}}
        if path == "/brain/source":
            return {"source_id": "s1"}
        return {"status": "missing",
                "line": "I could not find a published statistic for this."}

    monkeypatch.setattr(brain_check, "_post", fake_post)
    ok, line, detail = brain_check.check("http://x", "q")
    assert ok is False
    assert line == "I could not find a published statistic for this."
    assert "missing" in detail


def test_brain_best_text_falls_through_statuses(monkeypatch):
    from pulse.brain_check import _best_text
    assert _best_text({"line": "the line"}) == "the line"
    assert _best_text({"answer": "the answer"}) == "the answer"
    assert _best_text({"caveats": ["first caveat", "second"]}) == "first caveat"
    assert _best_text({"options": "tweak this"}) == "tweak this"
    assert _best_text({}) == ""
    nxt = _best_text({"status": "analysis", "next": {
        "title": "The Numbers", "url": "https://www.the-numbers.com/x"}})
    assert "The Numbers" in nxt and "the-numbers.com" in nxt
    assert _best_text({"status": "analysis", "next": {"title": "Only"}}) == \
        "No dataset verdict; the brain points to Only as the source to check."

    # an 'analysis' status with no line still yields the brain's words
    def fake_post(base_url, path, payload, timeout):
        if path == "/brain/interpret":
            return {"decision_id": "d1", "reading": {}}
        if path == "/brain/source":
            return {"source_id": "s1"}
        return {"status": "analysis", "caveats": ["no single dataset covers this"]}

    monkeypatch.setattr(brain_check, "_post", fake_post)
    ok, line, detail = brain_check.check("http://x", "q")
    assert ok is False
    assert line == "no single dataset covers this"


def test_pick_instruction_has_no_seeded_subjects():
    for banned in ("football", "politics", "coffee", "nba", "election", "superman"):
        assert banned not in tm.PICK_INSTRUCTION.lower()
        assert banned not in tm.CLAIM_INSTRUCTION.lower()
        assert banned not in tm.LABEL_INSTRUCTION.lower()


def test_pool_posts_holds_old_labels_and_adds_new_ones():
    from pulse.job import POST_COLUMNS, pool_posts
    old = {"claim": "c", "posts": {"columns": POST_COLUMNS,
                                   "rows": [["x", "agree", "", 1, 0, 0, 0, "a1"], ["x", "agree", "", 2, 0, 0, 0, "b2"]]}}
    new = [["x", "disagree", "", 1, 0, 0, 0, "a1"], ["reddit", "disagree", "", 5, 0, 0, 0, "c3"]]
    rows = pool_posts(old, "c", new)
    assert [r[7] for r in rows] == ["a1", "b2", "c3"]
    assert rows[0][1] == "agree"  # a post already counted keeps its label
    assert pool_posts(old, "another claim", new) == new  # a different claim starts fresh
    legacy = {"claim": "c", "posts": {"columns": POST_COLUMNS[:7], "rows": [["x", "agree", "", 1, 0, 0, 0]]}}
    assert len(pool_posts(legacy, "c", new)) == 3  # older rows without an id are kept
