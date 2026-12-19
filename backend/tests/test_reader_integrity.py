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


@pytest.mark.parametrize("extra", [{"item": "Fictional City"}, {"date": "2026"}, {"unit": "kilograms"}])
def test_verifier_rejects_unstated_labels(extra):
    quote = "The city had 120 people in 2024."
    row = reader.Row(value="120", quote=quote, page=0, **extra)
    assert reader.verify([row], [{"text": quote, "url": "https://example.org", "title": "City"}]) == []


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
