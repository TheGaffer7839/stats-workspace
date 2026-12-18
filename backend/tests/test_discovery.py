import csv
import io

from fastapi.testclient import TestClient

from api import create_app
from evidence.discovery import Discovery, tables_for
from evidence.monid import MonidClient
from evidence.tables import parse_tables

FREE = {"type": "PER_CALL", "amount": {"value": 0, "currency": "USD"}}
PAID = {"type": "PER_CALL", "amount": {"value": 0.015, "currency": "USD"}}
URL = "https://example.com/data"
QUESTION = "Do morning classes score higher than afternoon classes?"
ROWS = [["class_time", "score"]] + [
    [group, str(score)] for group, scores in [
        ("morning", range(80, 92)), ("afternoon", range(60, 72))
    ] for score in scores
]
HTML = "<table>" + "".join(
    "<tr>" + "".join(f"<{tag}>{cell}</{tag}>" for cell in row) + "</tr>"
    for i, row in enumerate(ROWS) for tag in ["th" if i == 0 else "td"]
) + "</table>"


def stub(tmp_path, *, html=HTML, fetch_price=FREE, url=URL):
    calls = []
    def request(path, data):
        calls.append((path, data))
        fetch = (data.get("endpoint") == "/free/fetch" or
                 "fetch full HTML" in data.get("query", ""))
        endpoint = "/free/fetch" if fetch else "/free/search"
        if path == "/v1/discover":
            return {"results": [
                {"provider": "serpapi", "endpoint": "/search", "price": PAID},
                {"provider": "tinyfish", "endpoint": endpoint, "price": FREE},
            ]}
        if path == "/v1/inspect":
            kind = "body" if fetch else "queryParams"
            return {"price": fetch_price if fetch else FREE, "input": {
                kind: {"type": "object", "properties": {x: {} for x in ("query", "purpose", "urls",
                      "format", "include_selectors", "per_url_timeout_ms")}}}}
        output = {"results": [{"url": url, "title": "Example", **(
            {"text": html} if fetch else {"snippet": "Example source"})}]}
        return {"status": "COMPLETED", "providerResponse": {"httpStatus": 200},
                "price": FREE, "billing": {"reportedCost": {"value": 0}},
                "output": output, "runId": "fetch-run" if fetch else "search-run"}
    monid = MonidClient(request=request)
    return TestClient(create_app(tmp_path / "discovery.sqlite3", monid_client=monid)), calls


def search(client):
    response = client.post("/evidence/discover", json={"question": QUESTION})
    assert response.status_code == 200, response.text
    return response.json()


def preview(client, result):
    return client.post("/evidence/preview", json={"search_id": result["search_id"], "index": 0})


def test_discover_review_import_and_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("BREAKPOINT_PUBLIC_DEMO", "1")
    client, calls = stub(tmp_path)
    result = search(client)
    assert result["sources"][0]["url"] == URL
    response = preview(client, result)
    assert response.status_code == 200, response.text
    record = response.json()["previews"][0]
    assert record["columns"] == ROWS[0] and record["sample"] == ROWS[1:7]
    assert record["n"] == 24
    response = client.post("/evidence/import", json={"preview_id": record["preview_id"]})
    assert response.status_code == 200, response.text
    snap = response.json()
    assert snap["question"] == QUESTION and snap["meta"]["url"] == URL
    assert [r["run_id"] for r in snap["meta"]["receipts"]] == ["search-run", "fetch-run"]
    dataset = client.get("/datasets/" + snap["dataset_id"])
    assert list(csv.reader(io.StringIO(dataset.text))) == ROWS
    answer = client.post("/datasets/" + snap["dataset_id"] + "/answer", json={"question": QUESTION})
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "answered", answer.text
    assert [p for p, _ in calls] == ["/v1/discover", "/v1/inspect", "/v1/run"] * 2


def test_preview_requires_server_search_and_paid_fetch_is_blocked(tmp_path):
    client, calls = stub(tmp_path, fetch_price=PAID)
    assert client.post("/evidence/preview", json={"search_id": "0"*32, "index": 0}).status_code == 404
    assert client.post("/evidence/import", json={"preview_id": "0"*32}).status_code == 404
    assert not calls
    result = search(client)
    assert client.post("/evidence/preview", json={"search_id": result["search_id"], "index": 1}).status_code == 404
    assert preview(client, result).status_code == 502
    assert len([p for p, _ in calls if p == "/v1/run"]) == 1


def test_tables_require_complete_rectangular_data():
    for html in ["<p>A list of meals</p>", "<table><tr><th colspan='2'>x</th></tr><tr><td>a</td><td>b</td></tr></table>",
                 "<table><tr><td>a</td><td>a</td></tr><tr><td>1</td><td>2</td></tr></table>"]:
        assert tables_for({"url": URL, "tables": parse_tables(html)}) == []
    assert not tables_for({"url": URL, "tables": parse_tables(HTML), "truncated": True})
    assert tables_for({"url": URL+".csv", "text": "name,value\na,2\nb,3\n"}) == [
        ("csv", [["name", "value"], ["a", "2"], ["b", "3"]], "CSV")]
    assert not tables_for({"url": URL+".csv", "text": "name,value\na,2,3\n"})


def test_expired_token():
    now = 0
    class Fake:
        def search(self, *args, **kwargs):
            return {"sources": [], "receipt": {}}
    discovery = Discovery(Fake(), clock=lambda: now)
    result = discovery.search(QUESTION)
    now = 901
    try:
        discovery.preview(result["search_id"], 0)
    except LookupError:
        return
    assert False, "Expired search was accepted"


def test_non_finite_numbers_rejected_on_import(tmp_path):
    html = "<table><tr><th>group</th><th>score</th></tr><tr><td>A</td><td>inf</td></tr><tr><td>B</td><td>2</td></tr></table>"
    client, _ = stub(tmp_path, html=html)
    record = preview(client, search(client)).json()["previews"][0]
    result = client.post("/evidence/import", json={"preview_id": record["preview_id"]})
    assert result.status_code == 422, result.text

def test_factual_question_never_calls_monid(tmp_path):
    client, calls = stub(tmp_path)
    for q in ("who invented the universe?", "Who wrote Hamlet?", "Define photosynthesis"):
        res = client.post("/evidence/discover", json={"question": q})
        assert res.status_code == 200
        assert res.json()["status"] == "needs_measurement"
        assert "search_id" not in res.json()
    assert not calls
    assert search(client)["status"] == "sources"


def test_calendar_and_presentation_tables_rejected(tmp_path):
    cells = [[31, 1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12, 13],
             [14, 15, 16, 17, 18, 19, 20], [21, 22, 23, 24, 25, 26, 27]]
    html = "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in cells) + "</table>"
    # Exact class of bad calendar shown in the browser; even fake header
    # markup does not turn the numeric day labels into measurements.
    for bad in (html, html.replace("<td>", "<th>").replace("</td>", "</th>"),
                HTML.replace("<table>", '<table role="presentation">'),
                "<table><tr><th>Mon</th><th>Tue</th><th>Wed</th><th>Thu</th><th>Fri</th><th>Sat</th><th>Sun</th></tr><tr><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td><td>6</td><td>7</td></tr></table>"):
        assert not tables_for({"url": URL, "tables": parse_tables(bad, require_header=True)})
    client, _ = stub(tmp_path, html=html)
    result = preview(client, search(client))
    assert result.status_code == 200 and result.json()["previews"] == []


def test_named_year_series_still_supported():
    html = "<table><tr><th>Player</th><th>2024</th><th>2025</th></tr><tr><td>Alex</td><td>12</td><td>14</td></tr></table>"
    assert tables_for({"url": URL, "tables": parse_tables(html, require_header=True)})
