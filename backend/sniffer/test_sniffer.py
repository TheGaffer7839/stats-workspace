"""Run with DIG_PATH set:  python backend/sniffer/test_sniffer.py"""
import os
import sys
import threading
import time
from unittest.mock import patch

sys.path[:0] = [os.path.dirname(__file__), os.environ["DIG_PATH"]]
import sniffer  # noqa: E402

sniffer._NAMES.update({name: name for name in sniffer.SAME.values()})  # offline geography lookup
rent = {"place": "United States", "unit": "%", "points": [{"label": "2022", "value": "8.3%"}, {"label": "2025", "value": "2.9%"}]}
ok, why = sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did rent rises slow after 2022?"})
assert ok and ok["change"] == "down 5.4 points", (ok, why)
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did rent rises slow in the UK?"})[0] is None
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "down", "question": "Did US rent rises slow?"})[0]
assert sniffer.figures(rent, {"a": "2022", "b": "2025", "move": "up", "question": "Did rent rises speed up?"})[0] is None
assert sniffer.figures(rent, {"a": "2022", "b": "2030", "move": "down", "question": "x"})[0] is None
assert "united states" not in sniffer.places_in("Do they tell us the truth?")
crowd = {"place": "Europe", "unit": "index", "points": [{"label": "1997", "value": "88,2"}, {"label": "2026", "value": "120,2"}]}
assert sniffer.figures(crowd, {"a": "1997", "b": "2026", "move": "up", "question": "Did crowds shrink?"})[0]["change"] == "up 36%"
homes = {"place": "England", "unit": "homes", "points": [{"label": "2012/13", "value": "26,101"}, {"label": "2024/25", "value": "43,058"}]}
assert sniffer.figures(homes, {"a": "2012/13", "b": "2024/25", "move": "flat", "question": "x"})[0] is None
cities = {"place": "many", "unit": "", "points": [{"label": "Germany", "value": "3.0"}, {"label": "United Kingdom", "value": "2.2"}]}
assert sniffer.figures(cities, {"a": "Germany", "b": "United Kingdom", "move": "down", "question": "Does the UK build less than Germany?"})[0]["change"] == "27% lower"
print("PASS figures are worked out in code; wrong directions and wrong countries are refused")


def check_reach():
    sniff = sniffer.Sniff("A / B")
    plans, calls = [], []
    lock = threading.Lock()
    active = peak = 0
    first = threading.Event()
    points = [{"label": "A", "value": "10"}, {"label": "B", "value": "20"}]

    def ask(prompt, payload, tokens, timeout):
        nonlocal active, peak
        assert 0 < timeout < 6 + tokens / 150
        if prompt == sniffer.ANGLES:
            plans.append(payload)
            keys = "abcdef" if len(plans) == 1 else "agh"
            angles = [dict(direction=k, angle=k, measure=k, search=k) for k in keys]
            angles[0].update(query=keys[0])
            return {"angles": [angles[0], dict(angles[0], search="repeat"), *angles[1:]]}
        if prompt == sniffer.PICK:
            return {"open": [{"n": r["n"]} for r in payload["results"]]}
        if prompt == sniffer.READ:
            with lock:
                active += 1
                peak = max(peak, active)
            first.wait(1)
            time.sleep(.02)
            with lock:
                active -= 1
            k = payload["angle"]["measure"]
            return {"published": k != "e", "finds": [dict(measure=k, basis="gap", points=points)]}
        assert prompt == sniffer.SUGGEST
        return {"suggestions": [
            dict(question=f"{f['measure']}?", idea=f["measure"], assumes="", own=False, direct=True, find=f["n"],
                 **f["pairs"][0], surprise=4, fit=4) for f in payload["finds"]]}

    original = sniff.suggest

    def publish():
        original()
        if sniff.view()["suggestions"]:
            first.set()

    sniff.suggest = publish

    def search(queries, goal, budget):
        assert budget is sniff.budget
        k, = queries
        calls.append(k)
        if k == "a":
            return [], ""
        if k == "h":
            raise TimeoutError
        return [{"url": "https://invalid.test/comments/" + k}, {"url": "https://invalid.test/" + k}], ""

    def dataset(tool, query, budget, countries):
        assert budget is sniff.budget and countries == ["World"]
        if query != "a" or tool != "owid":
            return [], ""
        text = "Entity | Code | Year | a\nWorld | | 2018 | 10\nWorld | | 2019 | 15\nWorld | | 2020 | 20"
        return [{"url": "https://invalid.test/a", "title": "a", "doc": {"text": text}}], ""

    def extract(urls, goal, budget):
        assert first.wait(2), "catalogue card should be visible before extraction finishes"
        assert budget is sniff.budget and all("comments" not in u for u in urls)
        return {sniffer.tools.page_key(u): {"url": u, "text": "A 10 B " + ("x" * 240 if u.endswith("/f") else "") + "20"}
                for u in urls}

    with patch.object(sniffer.llm, "ask", ask), patch.object(sniffer.tools, "search_web", search), \
            patch.object(sniffer.tools, "search", dataset), patch.object(sniffer.tools, "extract", extract):
        sniff.run()
    result = sniff.view()
    assert result["state"] == "done" and result["finds"] == 5, (result, sniff.notes)
    assert len(plans) == 2 and plans[1]["verified"] and plans[1]["already_shown"]
    assert sorted(calls) == list("abcdefgh") and 1 <= peak <= 4
    assert {s["measure"] for s in result["suggestions"]} == set("abcdg"), sniff.notes
    assert result["suggestions"][0]["measure"] == "a"
    assert all(s["change"] in ("100% higher", "up 100%") and s["source"]["url"].endswith(s["measure"])
               for s in result["suggestions"])

    # At equal scores, a fourth source in a new direction beats a second from the first.
    spread = sniffer.Sniff(sniff.claim)
    for f, direction in zip(sniff.finds, "xxyz"):
        spread._keep(dict(f, direction=direction))
    with patch.object(sniffer.llm, "ask", ask):
        spread.suggest()
    assert [s["measure"] for s in spread.shown] == [sniff.finds[i]["measure"] for i in (0, 2, 3)]

    expired = sniffer.Sniff(sniff.claim)
    expired.t0 -= 60
    with patch.object(sniffer.llm, "ask") as model:
        expired.run()
        model.assert_not_called()
    assert expired.view() == {"state": "done", "finds": 0, "suggestions": []}

    single = sniffer.Sniff(sniff.claim)
    single._keep(sniff.finds[0])
    with patch.object(sniffer.llm, "ask", ask):
        single.suggest()
    assert len(single.shown) == 1
    invalid = sniffer.Sniff(sniff.claim)
    invalid._keep(sniff.finds[0])
    bad = dict(idea="a", own=False, direct=True, find=0, **sniffer._pairs(sniff.finds[0], sniff.claim)[0], surprise=5, fit=5)
    with patch.object(sniffer.llm, "ask", return_value={"suggestions": [
            dict(bad, question="999?"), dict(bad, question="@handle?"), dict(bad, question="?", own=True),
            dict(bad, question="?", direct=False), dict(bad, question="?", idea="directory entries")]}):
        invalid.suggest()
    assert not invalid.shown
    with patch.object(sniffer.llm, "ask", side_effect=TimeoutError):
        invalid.run()
    assert invalid.view()["state"] == "done"


check_reach()
print("PASS two outward rounds, separate measures, bounded reads, grounded points and quiet failure")


def check_scope():
    def pairs(kind, a, b, claim=""):
        return sniffer._pairs({"basis": kind, "points": [{"label": a, "value": "20"},
                                                          {"label": b, "value": "10"}]}, claim)

    assert pairs("series", "2020", "2019") == [{"a": "2019", "b": "2020", "move": "up"}]
    assert not pairs("series", "A 2019", "B 2020")
    assert not pairs("series", "A", "B")
    assert not pairs("gap", "A", "B", "A / BB")
    assert not pairs("gap", "A", "B", "A")
    assert pairs("gap", "A", "B", "A / B")
    sniff = sniffer.Sniff("")
    angle = dict(direction="a", angle="b", measure="c")
    doc = dict(url="https://invalid.test/", title="c", text="2019 10 2020 20")
    points = [dict(label="2019", value="10"), dict(label="2020", value="20")]
    for measure in ("entries", "listings", "profile count", "directory size", "listed items"):
        sniff._verify(doc, angle, [dict(basis="series", measure=measure, points=points)])
    sniff._verify(dict(doc, title="List of items"), angle, [dict(basis="series", measure="c", points=points)])
    assert not sniff.finds
    table = "year | value\nWorld | 2018 | 10\nWorld | 2019 | 12.34\nWorld | 2020 | 13\nX | 2021 | 18"
    hit = dict(url=doc["url"], title="a: c (WLD)", doc={"text": table})
    with patch.object(sniffer.tools, "search", return_value=([hit], "")):
        sniff._datasets("worldbank", angle)
    assert len(sniff.finds) == 1
    assert [p["value"] for p in sniff.finds[0]["points"]] == ["10", "12.34", "13"]


check_scope()
print("PASS catalogue series, listing rejection and claim-scoped pairs")
