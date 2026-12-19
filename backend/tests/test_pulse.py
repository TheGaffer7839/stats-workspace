"""Pulse tests: offline, with fakes for Monid, the LLM and the brain."""
from __future__ import annotations

import json

import pytest

import pulse.topics as tm
from pulse import job
from pulse.firehose import Post, Thread, social_links
from pulse.monid_social import PaidBlocked, SocialMonid
from pulse.topics import ClaimForm, Label, TopicFound


# ---------------------------------------------------------------- firehose

def test_social_links_from_urls_too():
    # A Reddit popular-feed post carries its comment permalink in the url.
    links = social_links(["", "https://www.reddit.com/r/baking/comments/xyz789/"])
    assert ("reddit", "https://www.reddit.com/r/baking/comments/xyz789") in links


def test_social_links_found_deduped_in_order():
    texts = [
        "look at https://www.reddit.com/r/baking/comments/abc123/ great thread",
        "same again https://www.reddit.com/r/baking/comments/abc123/",
        "tiktok https://www.tiktok.com/@cook/video/7665075736742530317 and https://youtu.be/jNQXAC9IVRw",
        "not a link https://example.com/nope",
    ]
    links = social_links(texts)
    assert links == [
        ("reddit", "https://www.reddit.com/r/baking/comments/abc123"),
        ("tiktok", "https://www.tiktok.com/@cook/video/7665075736742530317"),
        ("youtube", "https://youtu.be/jNQXAC9IVRw"),
    ]


def test_flatten_dedupes_and_tags_threads():
    post = Post(platform="x", url="u1", text="hello world")
    reply = Post(platform="x", url="u2", text="reply one")
    fire = job.Firehose(posts=[post, post], threads=[Thread(post=post, replies=[reply, reply])])
    units = job._flatten(fire)
    assert [(p.text, t) for p, t in units] == [("hello world", -1), ("reply one", 0)]


def test_discovery_view_spreads_across_threads():
    top = [Post(platform="x", url=f"t{i}", text=f"top {i}") for i in range(3)]
    units = [(p, -1) for p in top]
    for thread in range(3):
        for i in range(4):
            units.append((Post(platform="x", url=f"r{thread}_{i}",
                               text=f"thread {thread} reply {i}"), thread))
    view = job._discovery_view(units, 6)
    assert [p.text for p, _ in view] == ["top 0", "top 1", "top 2",
                                         "thread 0 reply 0", "thread 1 reply 0",
                                         "thread 2 reply 0"]


def test_pool_prefers_evidence_threads_over_the_rest():
    evidence = [Post(platform="x", url="e1", text="evidence post")]
    units = [
        (Post(platform="x", url="a", text="thread mate a"), 0),
        (Post(platform="x", url="b", text="unrelated b"), 1),
        (Post(platform="x", url="e1", text="evidence post"), 0),
    ]
    pool = job._pool([], evidence, units, {0})
    assert [p.url for p in pool] == ["e1", "a", "b"]


# ------------------------------------------------------------------ shares

def test_compute_shares_is_pure_arithmetic():
    assert job.compute_shares(["agree"] * 30 + ["disagree"] * 10 + ["unrelated"]) == (30, 10, 40, 0.75)
    assert job.compute_shares([]) == (0, 0, 0, 0.0)
    assert job.compute_shares(["disagree", "disagree"]) == (0, 2, 2, 0.0)


# ------------------------------------------------------------- paid refusal

class FakeMonidClient:
    def __init__(self, price=None):
        self.calls: list[tuple[str, dict]] = []
        self.price = price or {"type": "PER_CALL", "amount": {"value": 0, "currency": "USD"}}

    def request(self, path, payload):
        self.calls.append((path, payload))
        if path == "/v1/inspect":
            return {"price": self.price}
        raise AssertionError(f"unexpected path {path}")


def test_not_on_allowlist_refused_without_any_request():
    client = FakeMonidClient()
    social = SocialMonid(client=client)
    with pytest.raises(PaidBlocked):
        social.run("/free/x/search-paid", {"query": "site:x.com"})
    assert client.calls == []


def test_nonzero_price_refused_before_run():
    client = FakeMonidClient(price={"type": "PER_CALL", "amount": {"value": 0.002, "currency": "USD"}})
    social = SocialMonid(client=client)
    with pytest.raises(PaidBlocked):
        social.run("/free/x/search", {"query": "site:x.com"})
    assert [path for path, _ in client.calls] == ["/v1/inspect"]  # never /v1/run


# ------------------------------------------------------------- full pipeline

class FakeSocial:
    """Stands in for SocialMonid: expansion queries answer from a pool."""

    def __init__(self, expansion_posts):
        self.expansion_posts = expansion_posts
        self.spent = 0.0
        self.queries: list[str] = []

    def run(self, endpoint, body, deadline=None):
        assert endpoint == "/free/x/search"
        self.queries.append(body["query"])
        return {"posts": [p.__dict__ for p in self.expansion_posts]}


def make_units(n: int, platform: str = "x") -> list[Post]:
    return [Post(platform=platform, url=f"https://x.com/u/status/{i}",
                 text=f"post number {i} about the discussion") for i in range(n)]


class PipelineFakes:
    """One patch point for every LLM call: pulse.topics.structured.

    Label budgets are counted per claim, so each topic gets exactly
    label_agree agrees and label_disagree disagrees across all its batches.
    """

    def __init__(self, topics, *, label_agree=40, label_disagree=20, queries=None):
        self.topics = topics
        self.label_agree = label_agree
        self.label_disagree = label_disagree
        self.queries = queries or ["people and money", "site:x.com money debate"]
        self.instruction_seen: list[str] = []
        self.budgets: dict[str, list[int]] = {}  # claim -> [issued_agree, issued_disagree]

    def __call__(self, client, model, instruction, payload):
        self.instruction_seen.append(instruction)
        if model is tm.TopicSet:
            assert "posts" in payload
            return model(topics=self.topics)
        if model is tm.ClaimForm:
            return model(claim=f"Claim about {payload['topic']}",
                         question=f"Do most people agree that {payload['topic']}?")
        if model is tm.QuerySet:
            return model(queries=self.queries)
        if model is tm.LabelBatch:
            claim = payload["claim"]
            spent = self.budgets.setdefault(claim, [0, 0])
            labels = []
            for _ in payload["posts"]:
                if spent[0] < self.label_agree:
                    labels.append("agree")
                    spent[0] += 1
                elif spent[1] < self.label_disagree:
                    labels.append("disagree")
                    spent[1] += 1
                else:
                    labels.append("unrelated")
            return model(labels=[Label(label=label) for label in labels])
        raise AssertionError(f"unexpected model {model}")


def run_pipeline(tmp_path, topics, *, n_expansion=100, brain_ok=True,
                 label_agree=40, label_disagree=20):
    """Run job.main with fakes; return (code, doc or None, log text, brain calls)."""
    units = make_units(150)
    social = FakeSocial(make_units(n_expansion))
    log_file = tmp_path / "pulse.log"
    pulse_file = tmp_path / "pulse.json"
    fakes = PipelineFakes(topics, label_agree=label_agree, label_disagree=label_disagree)
    brain_calls = []

    def fake_brain(base_url, question, timeout=100.0):
        if brain_ok:
            brain_calls.append(question)
            return True, "300 of 400 people agree", "answered with data rows"
        return False, "", "brain status 'no_answer'"

    original = tm.structured
    tm.structured = fakes
    try:
        code = job.main(
            firehose_fn=lambda s, l, d: job.Firehose(posts=units[:60], threads=[], notes=["fake"]),
            llm=object(), brain_fn=fake_brain, social=social,
            pulse_file=pulse_file, log_file=log_file, budget=60)
    finally:
        tm.structured = original
    doc = json.loads(pulse_file.read_text()) if pulse_file.exists() else None
    log_text = log_file.read_text() if log_file.exists() else ""
    return code, doc, log_text, brain_calls


def test_pipeline_keeps_two_topics_with_correct_schema(tmp_path):
    found = [TopicFound(topic="Discussion about everyday bread prices", evidence=[0, 1, 2]),
             TopicFound(topic="Whether short films beat long films", evidence=[3, 4])]
    code, doc, log_text, brain_calls = run_pipeline(tmp_path, found)
    assert code == 0
    assert doc is not None
    assert len(doc["topics"]) == 2
    for topic in doc["topics"]:
        assert set(topic) == {"topic", "claim", "share_agree", "n", "platforms", "answer_line", "question"}
        assert topic["n"] == 60
        assert topic["share_agree"] == pytest.approx(round(40 / 60, 4))
        assert topic["platforms"] == ["x"]
        assert topic["answer_line"] == "300 of 400 people agree"
        assert "post number" not in json.dumps(topic)  # no post text in the output
    assert len(brain_calls) == 2


def test_expansion_queries_forced_to_platform_scope(tmp_path):
    found = [TopicFound(topic="Discussion", evidence=[0])]
    code, doc, log_text, _ = run_pipeline(tmp_path, found)
    assert code == 0
    # the unscoped query got the platform scope prepended; both were used
    assert "site:x.com people and money" in log_text
    assert "site:x.com money debate" in log_text


def test_pipeline_drops_topics_below_min_n(tmp_path):
    found = [TopicFound(topic="Small discussion", evidence=[0])]
    code, doc, log_text, brain_calls = run_pipeline(tmp_path, found,
                                                    label_agree=20, label_disagree=20)
    assert code == 0
    assert doc is None  # nothing kept -> no file written
    assert "n 40 < 50" in log_text
    assert brain_calls == []  # never reached the brain


def test_pipeline_drops_when_brain_cannot_check(tmp_path):
    found = [TopicFound(topic="Big discussion", evidence=[0])]
    code, doc, log_text, brain_calls = run_pipeline(tmp_path, found, brain_ok=False)
    assert code == 0
    assert doc is None
    assert "kept=False" in log_text


def test_pipeline_keeps_last_good_file_when_nothing_survives(tmp_path):
    pulse_file = tmp_path / "pulse.json"
    pulse_file.write_text(json.dumps({"generated_at": "old", "topics": [{"topic": "old"}]}))
    found = [TopicFound(topic="Big discussion", evidence=[0])]
    code, doc, log_text, _ = run_pipeline(tmp_path, found, brain_ok=False)
    assert code == 0
    assert json.loads(pulse_file.read_text())["generated_at"] == "old"
    assert "keeping last good file" in log_text


def test_pipeline_drops_when_no_topics_found(tmp_path):
    code, doc, log_text, _ = run_pipeline(tmp_path, [])
    assert code == 0
    assert doc is None
    assert "no clear disagreement" in log_text


def test_discovery_instruction_has_no_seeded_topics():
    # The instruction itself must not name any subject; topics come from posts.
    assert "posts" in tm.DISCOVERY_INSTRUCTION.lower()
    for banned in ("sports", "politics", "food", "music", "celebrit"):
        assert banned not in tm.DISCOVERY_INSTRUCTION.lower()


# ------------------------------------------------------------------ labeling

def test_label_batch_mismatch_marks_unrelated_not_repaired(tmp_path):
    def fake_structured(client, model, instruction, payload):
        # Model returns fewer labels than posts: the batch must be dropped
        # (marked unrelated), never silently repaired.
        return model(labels=[Label(label="agree"), Label(label="disagree")])

    original = tm.structured
    tm.structured = fake_structured
    try:
        log_lines = []
        labels = tm.label_posts(object(), "claim", make_units(5), batch_size=10,
                                log=lambda step, detail, outcome: log_lines.append(f"{detail} {outcome}"))
        assert labels == ["unrelated"] * 5
        assert any("dropped" in line for line in log_lines)
    finally:
        tm.structured = original
