from scripts import facts_eval


def test_eval_matrix_is_broad_and_default_has_eight_cases():
    assert len(facts_eval.CASES) == 20
    assert len(facts_eval.CORE) == 8
    assert set(facts_eval.CORE) <= set(facts_eval.CASES)


def test_summary_preserves_partial_and_never_grades_accuracy():
    result = facts_eval.summarize({
        "case": "rivers", "seconds": 12,
        "answer": {"status": "answered", "facts": [{"found": True}, {"found": False}],
                   "chart": {"kind": "bars"}, "analysis": {"findings": ["a"], "offers": ["b"]}},
        "stages": {"source": {"response": {"route": "web"}}},
    })
    assert result["facts_found"] == 1 and result["facts_requested"] == 2
    assert result["factual_grade"] == "manual_review_required"
    assert result["route"] == "web" and result["chart"]


def test_timeout_is_not_reported_as_an_answer():
    result = facts_eval.summarize({"case": "space", "error": "timeout", "seconds": 100})
    assert result["status"] == "timeout"


def test_trace_budget_and_atomic_json(tmp_path):
    trace = facts_eval.Trace(tmp_path / "trace.jsonl")
    assert trace.take("llm", 1)
    assert not trace.take("llm", 1)
    trace.event("stage_start", stage="interpret")
    assert '"stage": "interpret"' in (tmp_path / "trace.jsonl").read_text()
    dest = tmp_path / "result.json"
    facts_eval.write_json(dest, {"status": "partial"})
    assert facts_eval.read_json(dest)["status"] == "partial"
