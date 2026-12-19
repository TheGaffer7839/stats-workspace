"""Release safety for the open-web reader: never fetch arbitrary URLs locally."""
import pytest
from brain import reader


@pytest.mark.parametrize("value,quote", [("12", "The total was 120."), ("5", "The temperature was -5."),
    ("23", "There were 2 groups and 3 rows."), ("2", "The value is 2.5.")])
def test_verifier_does_not_accept_numeric_substrings(value, quote):
    rows = [reader.Row(value=value, quote=quote, page=0)]
    assert reader.verify(rows, [{"text": quote, "url": "https://example.org", "title": "Source"}]) == []


def test_verifier_accepts_literal_value():
    quote = "The total was 1,200 people."
    rows = [reader.Row(value="1,200", quote=quote, page=0)]
    assert len(reader.verify(rows, [{"text": quote, "url": "https://example.org", "title": "Source"}])) == 1


def test_untrusted_pages_only_go_through_gateway():
    class Monid:
        def fetch(self, urls, **kw):
            assert urls == ["https://example.org/article"]
            assert kw == {"prose": True}
            return {"receipt": {"run_id": "verified-run"}, "documents": [
                {"url": urls[0], "text": "A relevant source sentence. " * 20},
                {"url": urls[0], "final_url": "http://127.0.0.1/", "text": "Private " * 50},
            ]}
    urls = ["http://127.0.0.1/", "http://localhost/", "https://example.org/article"]
    assert reader._pages(None, urls) == []
    pages = reader._pages(Monid(), urls)
    assert len(pages) == 1
    assert pages[0]["receipts"] == [{"run_id": "verified-run"}]


@pytest.mark.parametrize("extra", [{"item": "Fictional City"}, {"date": "2026"}])
def test_verifier_rejects_unstated_labels(extra):
    quote = "The city had 120 people in 2024."
    row = reader.Row(value="120", quote=quote, page=0, **extra)
    assert reader.verify([row], [{"text": quote, "url": "https://example.org", "title": "City"}]) == []


def test_verifier_never_passes_on_an_unstated_unit():
    quote = "The city had 120 people in 2024."
    row = reader.Row(value="120", unit="kilograms", quote=quote, page=0)
    kept = reader.verify([row], [{"text": quote, "url": "https://example.org", "title": "City"}])
    assert [k["unit"] for k in kept] == [""]


def test_answer_carries_all_returned_source_quotes_and_receipts(monkeypatch):
    quote = "The city had 120 people in 2024."
    docs = [{"text": quote, "url": "https://example.org", "title": "City",
             "receipts": [{"run_id": "search"}, {"run_id": "fetch"}]}]
    rows = reader.verify([reader.Row(value="120", quote=quote, page=0,
                                    item="City", date="2024", unit="people")], docs)
    assert len(rows) == 1
    monkeypatch.setattr(reader, "retrieve", lambda *a: (docs, ["Monid"]))
    monkeypatch.setattr(reader, "read", lambda *a: rows)
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Say(line="The city had 120 people in 2024."))
    result = reader.answer(None, "Population?", None, None)
    assert result["quotes"] == [{"quote": quote, "url": "https://example.org", "title": "City"}]
    assert [r["run_id"] for r in result["receipts"]] == ["search", "fetch"]


def _count_case():
    from test_brain import reading
    from brain.interpret import Interpretation
    item = Interpretation.model_validate(reading(
        measure="number of employees", comparison="versus",
        entities=[{"name": n, "kind": "organization", "status": "real", "named": True}
                  for n in ["Alpha", "Beta"]]))
    docs = [{"title": n, "url": "https://en.wikipedia.org/wiki/" + n,
             "text": f"No. of employees | {v} |", "receipts": [{"run_id": n}]}
            for n, v in [("Alpha", "125"), ("Beta", "150")]]
    return item, "Which company has more employees, Alpha or Beta?", docs


def test_generic_named_count_without_model(monkeypatch):
    item, question, docs = _count_case()
    monkeypatch.setattr(reader, "read", lambda *a: pytest.fail("literal count needs no model"))
    result = reader.answer_from_documents(None, question, item, docs, [])
    assert result["status"] == "answered"
    assert "Beta has 25 more" in result["line"]
    assert len(result["quotes"]) == 2
    assert len(result["receipts"]) == 2


@pytest.mark.parametrize("change", ["wrong field", "wrong hostname", "wrong title", "conflicting", "missing", "scope"])
def test_generic_named_count_requires_complete_exact_evidence(change):
    item, question, docs = _count_case()
    if change == "wrong field":
        docs[0]["text"] = "No. of former employees | 125 |"
    elif change == "wrong hostname":
        docs[0]["url"] = "https://example.org/wiki/Alpha"
    elif change == "wrong title":
        docs[0]["title"] = "Alpha Holdings"
    elif change == "conflicting":
        docs[0]["text"] += "\nNo. of employees | 100 |"
    elif change == "missing":
        docs.pop()
    elif change == "scope":
        question += " in 2024"
    assert reader.literal_count_rows(item, question, docs) == []


def test_generic_count_reads_html_and_pipe_format():
    item, question, docs = _count_case()
    item = item.model_copy(update={"measure": "employees"})
    docs[0]["text"] = reader._strip("<table><tr><th>No. of employees</th><td>125</td></tr></table>")
    docs[1]["text"] = "| Number of employees | 150 |"
    assert len(reader.literal_count_rows(item, question, docs)) == 2


def test_named_sources_can_be_fetched_through_monid(monkeypatch):
    item, question, docs = _count_case()
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Where())
    monkeypatch.setattr(reader, "_wiki_page", lambda *a: None)
    monkeypatch.setattr(reader, "_direct", lambda url: None)   # direct fetch unavailable: Monid fetches

    class Monid:
        def fetch(self, urls, **kw):
            assert urls == [d["url"] for d in docs]
            assert kw == {"prose": True}
            return {"receipt": {"run_id": "named-fetch"}, "documents": [
                dict(d, text=d["text"] + "\n" + "Relevant source context. " * 12) for d in docs
            ]}

    retrieved, _ = reader.retrieve(None, question, item, None, Monid())
    assert len(reader.literal_count_rows(item, question, retrieved)) == 2
    assert all(d["receipts"] == [{"run_id": "named-fetch"}] for d in retrieved)


@pytest.mark.parametrize("measure", ["number of employees of the company", "total number of employees of each organization"])
def test_generic_count_accepts_redundant_subject_label(measure):
    item, question, docs = _count_case()
    item = item.model_copy(update={"measure": measure})
    assert len(reader.literal_count_rows(item, question, docs)) == 2


def test_generic_count_rejects_measure_qualifiers():
    item, question, docs = _count_case()
    item = item.model_copy(update={"measure": "number of full-time employees of the company"})
    assert reader.literal_count_rows(item, question, docs) == []


def test_retrieval_deadline_does_not_start_another_wikipedia_search(monkeypatch):
    from threading import Event
    from time import monotonic

    item, question, _ = _count_case()
    release = Event()
    monkeypatch.setattr(reader, "structured", lambda *a: reader.Where())
    monkeypatch.setattr(reader, "_wiki_page", lambda *a: release.wait(3) and None)
    monkeypatch.setattr(reader, "_wiki_search", lambda *a: pytest.fail("deadline expired"))
    start = monotonic()
    try:
        docs, _ = reader.retrieve(None, question, item, None, deadline=0.05)
        assert docs == []
        assert monotonic() - start < 1
    finally:
        release.set()
