import pytest

from brain import routes
from test_brain import Scripted, app, reading


@pytest.mark.parametrize("years, expected", [
    ([2015, 2016, 2017, 2018], 1),
    ([2015, 2016, 2018], 2),
    ([2016, 2017, 2018], 2),
    ([2015, 2015, 2015], 2),
    ([], 2),
])
def test_extra_pass_only_when_the_computed_series_is_incomplete(tmp_path, monkeypatch, years, expected):
    client = app(tmp_path, Scripted())
    question = "How did annual output change from 2015 to 2018?"
    item = reading(comparison="over time", need={"row": "year", "columns": ["year", "output"]}, time={"asked": "2015 to 2018", "chosen": "2015 to 2018",
                   "default_used": False, "start": "2015-01-01", "end": "2018-12-31"})
    original = {"status": "answered", "kind": "findings", "line": "A verified trend.",
                "verdict": "mixed", "dig": {"records": []}, "analysis": {"findings": []},
                "quotes": [{"url": "https://example.org", "quote": "A verified trend."}],
                "table": {"columns": ["finding", "source"], "rows": [["Trend", "Source"]]},
                "data": {"columns": ["place", "year", "output"], "rows": [["Region", y, 20] for y in years]}}
    calls = []

    def read(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return original.copy()
        return None

    monkeypatch.setattr(routes, "source", lambda *a, **kw: {"route":"missing", "need": {}, "tried":[]})
    monkeypatch.setattr(routes.reader, "answer", read)
    result = client.post("/brain/source", json={"question":question, "reading":item}).json()
    answer = client.post("/brain/answer", json={"source_id":result["source_id"]}).json()
    assert len(calls) == expected
    for key in ("line", "data", "verdict", "quotes"):
        assert answer[key] == original[key]
