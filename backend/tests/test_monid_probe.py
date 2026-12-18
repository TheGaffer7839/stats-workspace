"""Paid probe must never execute on uninspected or increased pricing."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "monid_probe", Path(__file__).resolve().parents[1] / "scripts" / "monid_probe.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def price(value):
    return {"type": "PER_CALL", "amount": {"value": value, "currency": "USD"}}


def search_price():
    return {"type": "TIERED", "amount": price(.0005)["amount"], "default": price(.0005),
            "tiers": [{"label": "Crawled page", "selector": {"key": "crawledPages", "in": "output"},
                       "price": price(.0005)}]}


class Fake:
    def __init__(self, name, pricing):
        self.name = name
        self.pricing = pricing
        self.calls = []

    def request(self, path, payload):
        self.calls.append(path)
        provider, endpoint, location, params, _ = module.PROBES[self.name]
        if path == "/v1/inspect":
            return {"provider": provider, "endpoint": endpoint, "price": self.pricing,
                    "input": {location: {"type": "object", "properties": dict.fromkeys(params),
                                         "required": list(params)}}}
        assert path == "/v1/run"
        assert payload == {"provider": provider, "endpoint": endpoint, "input": {location: params}}
        return {"status": "COMPLETED", "providerResponse": {"httpStatus": 200},
                "price": self.pricing, "billing": {"reportedCost": {"value": 100, "currency": "USD", "unit": "MICRO_DOLLAR"}},
                "cost": {"value": .0001, "currency": "USD"}, "output": {"rows": [1, 2]}}


@pytest.mark.parametrize("name,pricing", [
    ("search", search_price()), ("weather", price(.01)), ("scholar", price(.00015)),
])
def test_inspect_and_single_run(name, pricing):
    client = Fake(name, pricing)
    module.probe(client, name)
    assert client.calls == ["/v1/inspect"]
    module.probe(client, name, True)
    assert client.calls == ["/v1/inspect", "/v1/inspect", "/v1/run"]


@pytest.mark.parametrize("name,pricing", [
    ("search", {**search_price(), "flatFee": {"value": 1, "currency": "USD"}}),
    ("search", {**search_price(), "tiers": []}),
    ("weather", price(.0101)),
    ("scholar", {"type": "PER_RESULT", "amount": {"value": .00015, "currency": "USD"}}),
])
def test_unexpected_prices_block_execution(name, pricing):
    client = Fake(name, pricing)
    with pytest.raises(module.MonidError):
        module.probe(client, name, True)
    assert client.calls == ["/v1/inspect"]


def test_live_microdollar_costs_agree():
    assert module.usd({"value": 1500, "currency": "USD", "unit": "MICRO_DOLLAR"},
                      billing=True) == module.Decimal("0.0015")
    assert module.usd({"value": 150, "currency": "USD", "unit": "MICRO_DOLLAR"},
                      billing=True) == module.Decimal("0.00015")


def test_pending_is_not_reexecuted():
    assert module.report("weather", {"status": "RUNNING", "runId": "example"}) is False


def test_unknown_units_fail():
    with pytest.raises(module.MonidError):
        module.usd({"value": 1, "currency": "USD", "unit": "UNKNOWN"}, billing=True)


def test_disagreeing_receipt_fails():
    with pytest.raises(module.MonidError):
        module.report("weather", {"status": "COMPLETED", "providerResponse": {"httpStatus": 200},
                      "price": price(.01), "cost": {"value": .01, "currency": "USD"},
                      "billing": {"reportedCost": {"value": 9000, "currency": "USD", "unit": "MICRO_DOLLAR"}},
                      "output": {"rows": [1]}})
