import unittest

from evidence.monid import MonidClient, MonidError, is_free, public_url
from evidence.tables import parse_tables

FREE = {"type": "PER_CALL", "amount": {"value": 0, "currency": "USD"}}
PAID = {"type": "PER_CALL", "amount": {"value": 0.015, "currency": "USD"}}


class EvidenceTests(unittest.TestCase):
    def make_client(self, kind, output, price=FREE, status=200, cost=0):
        endpoint = "/free/search" if kind == "queryParams" else "/free/fetch"
        calls = []

        def request(path, data):
            calls.append((path, data))
            if path == "/v1/discover":
                return {"results": [
                    {"provider": "serpapi", "endpoint": "/search", "price": PAID},
                    {"provider": "tinyfish", "endpoint": endpoint, "price": FREE},
                ]}
            if path == "/v1/inspect":
                return {"price": price, "input": {kind: {"type": "object", "properties": {"query": {}, "purpose": {}, "urls": {}, "format": {}, "include_selectors": {}, "per_url_timeout_ms": {}}}}}
            return {"status": "COMPLETED", "providerResponse": {"httpStatus": status}, "price": FREE, "billing": {"reportedCost": {"value": cost}}, "output": output, "runId": "test-run"}

        return MonidClient(request=request), calls

    def test_saved_cost_and_conflicting_telemetry(self):
        client, _ = self.make_client("queryParams", {})
        request = client.request
        def recorded(path, data):
            result = request(path, data)
            if path == "/v1/run":
                result.pop("billing")
                result["cost"] = {"value": 0, "currency": "USD"}
            return result
        client.request = recorded
        self.assertEqual(client.search("example")["receipt"]["reported_cost"]["value"], 0)
        client.request = lambda path, data: dict(request(path, data), cost={"value": 1})
        with self.assertRaises(MonidError):
            client.search("example")

    def test_cache_preserves_original_receipt(self):
        client, calls = self.make_client("queryParams", {"results":[{"url":"https://example.com","title":"Example"}]})
        client._cache_enabled = True
        first = client.search("test")
        second = client.search("test")
        self.assertEqual(len(calls), 3)
        self.assertEqual(first["receipt"]["run_id"], second["receipt"]["run_id"])
        self.assertTrue(second["receipt"]["cache_hit"])
        self.assertNotIn("cache_hit", first["receipt"])
        self.assertIn("test", first["receipt"]["selection"]["query"])
        self.assertEqual(first["receipt"]["selection"]["considered"][0]["provider"], "serpapi")
        client.search("different test")
        self.assertEqual(len(calls), 6)

    def test_search(self):
        client, calls = self.make_client("queryParams", {"results": [{"title": "Source", "url": "https://example.com/data", "snippet": "Evidence"}, {"url": "http://127.0.0.1"}]})
        result = client.search("Test claim")
        self.assertEqual([path for path, _ in calls], ["/v1/discover", "/v1/inspect", "/v1/run"])
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["receipt"]["run_id"], "test-run")
        self.assertEqual(calls[-1][1]["input"]["queryParams"]["query"], "Test claim")

    def test_discovery_miss_requires_free_inspection(self):
        for price in (FREE, PAID):
            client, calls = self.make_client("body", {"results": []}, price=price)
            request = client.request
            client.request = lambda path, data: {} if path == "/v1/discover" else request(path, data)
            if price == FREE:
                client.fetch(["https://example.com/data"])
                self.assertEqual(calls[-1][0], "/v1/run")
            else:
                with self.assertRaises(MonidError):
                    client.fetch(["https://example.com/data"])
                self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0], ("/v1/inspect", {"provider":"tinyfish","endpoint":"/free/fetch"}))

    def test_price_change_blocks_execution(self):
        client, calls = self.make_client("queryParams", {}, price=PAID)
        with self.assertRaises(MonidError):
            client.search("Test claim")
        self.assertEqual(len(calls), 2)

    def test_provider_failure_not_success(self):
        client, _ = self.make_client("queryParams", {}, status=404)
        with self.assertRaises(MonidError):
            client.search("Test claim")

    def test_fetch_preserves_table(self):
        html = "<table><tr><th>Year</th><th>Count</th></tr><tr><td>1995</td><td>12/48</td></tr></table>"
        client, calls = self.make_client("body", {"results": [{"url": "https://example.com/data", "text": html}], "errors": []})
        result = client.fetch(["https://example.com/data"])
        self.assertEqual(result["documents"][0]["tables"], [{"rows": [["Year", "Count"], ["1995", "12/48"]], "simple": True}])
        self.assertEqual(calls[-1][1]["input"]["body"]["include_selectors"], ["table"])
        self.assertEqual(calls[-1][1]["input"]["body"]["format"], "html")

    def test_live_paired_headers(self):
        from evidence.comparison import compare_rates
        html = """<table><tr><th>Player</th><th colspan="2">1995</th><th colspan="2">1996</th>
        <th colspan="2">1997</th><th colspan="2">Combined</th></tr>
        <tr><td>Derek Jeter</td><td>12/48</td><td>.250</td><td>183/582</td><td>.314</td>
        <td>190/654</td><td>.291</td><td>385/1284</td><td>.300</td></tr>
        <tr><td>David Justice</td><td>104/411</td><td>.253</td><td>45/140</td><td>.321</td>
        <td>163/495</td><td>.329</td><td>312/1046</td><td>.298</td></tr></table>"""
        comparison = compare_rates(parse_tables(html)[0])
        self.assertAlmostEqual(comparison["crossing"], 0.087752808)

    def test_complex_table_not_simple(self):
        self.assertFalse(parse_tables('<table><tr><th colspan="2">Title</th></tr><tr><td>a</td><td>b</td></tr></table>')[0]["simple"])

    def test_reject_nonpublic_url_and_prices(self):
        for url in ["http://localhost", "http://127.0.0.1", "http://169.254.169.254", "file:///etc/passwd", "https://user:password@example.com", "http://[::1]"]:
            self.assertFalse(public_url(url), url)
        for price in [PAID, {}, {**FREE, "flatFee": 1}, {**FREE, "type": "TIERED"}]:
            self.assertFalse(is_free(price))
        self.assertTrue(is_free(FREE))

    def test_unexpected_charge_errors(self):
        client, _ = self.make_client("queryParams", {}, cost=1)
        with self.assertRaises(MonidError):
            client.search("Test claim")


if __name__ == "__main__":
    unittest.main()
