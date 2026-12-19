"""Facts-first brain (ops 050): facts instead of table layouts, honest partial answers, safe direct fetch."""
from brain import facts, interpret, reader
from brain.interpret import Interpretation
from test_brain import reading


def _item(**kw):
    return Interpretation.model_validate(reading(**kw))


def test_facts_come_from_the_interpretation_one_per_thing():
    item = _item(comparison="versus", measure="height", entities=[
        {"name": "Alpha Tower", "kind": "other", "status": "real"},
        {"name": "Beta Tower", "kind": "other", "status": "real"},
        {"name": "Nowhere Tower", "kind": "other", "status": "nonexistent"}])
    fs = facts.facts(item)
    assert [(f["thing"], f["measure"]) for f in fs] == [("Alpha Tower", "height"), ("Beta Tower", "height")]
    assert "one row per" not in facts.summary(fs)


def test_model_facts_are_used_when_given():
    item = _item(measure="growth", facts=[{"thing": "Rent", "measure": "annual change", "period": "2015-2025", "unit": "%"},
                                         {"thing": "Wages", "measure": "annual change", "period": "2015-2025", "unit": "%"}])
    assert facts.summary(facts.facts(item)) == "Rent annual change (%); Wages annual change (%) · 2015-2025"


def test_time_slip_check_ignores_ordinary_words():
    data = {"issues": [], "entities": [], "time": {"asked": "last increase"}}
    assert interpret.no_silent_repair(data, "when did they last raise the price") == []
    data = {"issues": [], "entities": [], "time": {"asked": "last month"}}
    issues = interpret.no_silent_repair(data, "sales in the last mnth")
    assert issues and issues[0]["kind"] == "typo"


def test_direct_fetch_only_from_trusted_public_https_hosts():
    assert reader.trusted("https://www.ons.gov.uk/economy")
    assert reader.trusted("https://en.wikipedia.org/wiki/Alpha")
    assert reader.trusted("https://www.reuters.com/markets/")
    for url in ("http://en.wikipedia.org/wiki/Alpha", "https://127.0.0.1/", "https://localhost/x",
                "https://metadata.google.internal/", "https://example.org/a", "https://user:pw@www.bbc.co.uk/",
                "https://wikipedia.org.attacker.net/"):
        assert not reader.trusted(url), url


def test_untrusted_redirects_are_not_followed():
    handler = reader._TrustedRedirects()
    assert handler.redirect_request(None, None, 302, "", {}, "http://169.254.169.254/latest") is None
    assert handler.redirect_request(None, None, 302, "", {}, "https://evil.example/") is None


def test_nothing_found_names_the_facts_not_a_table(monkeypatch):
    item = _item(comparison="versus", measure="height", entities=[
        {"name": "Alpha Tower", "kind": "other", "status": "real"},
        {"name": "Beta Tower", "kind": "other", "status": "real"}])
    docs = [{"text": "Unrelated text without figures. " * 20, "title": "Gamma", "url": "https://en.wikipedia.org/wiki/Gamma"}]
    monkeypatch.setattr(reader, "retrieve", lambda *a: (docs, ["Wikipedia: Gamma"]))
    monkeypatch.setattr(reader, "read", lambda *a: [])
    result = reader.answer(None, "Which is taller, Alpha Tower or Beta Tower?", item, None)
    assert result["status"] == "missing"
    assert result["line"].startswith("I couldn’t find Alpha Tower height; Beta Tower height")
    assert "Gamma" in result["line"] and "row" not in result["line"] and result["options"] == []
