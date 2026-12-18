"""One paid, explicitly selected Monid call; never used by the web application."""
import argparse
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence.monid import BASE_URL, MAX_RESPONSE_BYTES, MonidClient, MonidError, NoRedirect

PROBES = {
    "search": ("search1api", "/promo/search", "body",
               {"query": "NASA GISS global annual temperature anomalies data table GISTEMP",
                "max_results": 3, "crawl_results": 2, "image": False, "language": "en"},
               Decimal("0.0015")),
    "weather": ("weather-underground", "/get_historical_airport_temperature_series", "queryParams",
                {"country_code": "US", "station_id": "KJFK", "timezone_name": "America/New_York",
                 "start_date": "20261101", "end_date": "20261107"},
                Decimal("0.01")),
    "scholar": ("litescrape", "/google/scholar", "queryParams",
                {"q": "Simpson's paradox baseball batting averages", "hl": "en",
                 "limit": 5, "sort": "relevance", "page": 1, "timeout": 20},
                Decimal("0.00015")),
}


def usd(amount, *, billing=False):
    if not isinstance(amount, dict) or amount.get("currency") != "USD":
        raise MonidError("Missing USD amount.")
    try:
        value = Decimal(str(amount.get("value")))
    except (InvalidOperation, ValueError):
        raise MonidError("Invalid price.") from None
    if not value.is_finite() or value < 0:
        raise MonidError("Invalid price.")
    unit = amount.get("unit")
    if billing and unit == "MICRO_DOLLAR":
        if value != value.to_integral_value():
            raise MonidError("Invalid fractional micro-dollar amount.")
        return value / Decimal(1_000_000)
    if unit is not None:
        raise MonidError("Unknown monetary unit.")
    return value


def per_call(price):
    if not isinstance(price, dict) or price.get("type") != "PER_CALL":
        raise MonidError("Expected fixed per-call pricing.")
    if set(price) - {"type", "amount", "notes"}:
        raise MonidError("Unexpected extra pricing terms.")
    return usd(price.get("amount"))


def estimate(name, price, inputs):
    if name != "search":
        return per_call(price)
    if not isinstance(price, dict) or price.get("type") != "TIERED":
        raise MonidError("Search pricing model changed.")
    if set(price) - {"type", "amount", "default", "tiers", "notes"}:
        raise MonidError("Unexpected extra search pricing terms.")
    base = per_call(price.get("default"))
    if usd(price.get("amount")) != base:
        raise MonidError("Unexpected search base pricing.")
    tiers = price.get("tiers")
    if not isinstance(tiers, list) or len(tiers) != 1:
        raise MonidError("Unexpected search tiers.")
    tier = tiers[0]
    if (not isinstance(tier, dict) or set(tier) - {"label", "selector", "price"}
            or not isinstance(tier.get("selector"), dict)
            or tier["selector"].get("key") != "crawledPages"
            or tier["selector"].get("in") != "output"):
        raise MonidError("Unexpected crawl pricing selector.")
    return base + per_call(tier.get("price")) * inputs["crawl_results"]


def preview(value, depth=0):
    """Bound output while showing response shape, count and examples."""
    if isinstance(value, dict):
        if depth >= 5:
            return {"keys": list(value)[:25]}
        return {k: preview(v, depth + 1) for k, v in list(value.items())[:25]}
    if isinstance(value, list):
        return {"count": len(value), "sample": [preview(v, depth + 1) for v in value[:2]]}
    if isinstance(value, str) and len(value) > 500:
        return {"length": len(value), "excerpt": value[:500]}
    return value


def probe(client, name, execute=False):
    provider, endpoint, location, params, ceiling = PROBES[name]
    identity = {"provider": provider, "endpoint": endpoint}
    details = client.request("/v1/inspect", identity)
    if any(details.get(k) != v for k, v in identity.items()):
        raise MonidError("Inspection identity mismatch.")
    schema = details.get("input", {}).get(location, {})
    if (schema.get("type") != "object" or not params.keys() <= schema.get("properties", {}).keys()
            or not set(schema.get("required", [])) <= params.keys()):
        raise MonidError("Provider input schema changed.")
    maximum = estimate(name, details.get("price"), params)
    if maximum > ceiling:
        raise MonidError("Inspected price exceeds probe ceiling.")
    print(f"{provider} {endpoint} | estimated maximum USD {maximum} (ceiling {ceiling})", flush=True)
    if not execute:
        print("Inspection only. Add --execute to make one paid call.")
        return
    start = perf_counter()
    result = client.request("/v1/run", {**identity, "input": {location: params}})
    print(f"Run latency: {perf_counter() - start:.3f}s")
    report(name, result)


def report(name, result):
    _, _, _, params, ceiling = PROBES[name]
    print(json.dumps(preview({k: result.get(k) for k in
                             ("runId", "status", "price", "billing", "cost", "output")}),
                     indent=2, ensure_ascii=False))
    if result.get("status") in {"RUNNING", "PENDING", "QUEUED"}:
        print("Still running. Check the same run with --run-id; do not execute again.")
        return False
    if result.get("status") != "COMPLETED" or result.get("providerResponse", {}).get("httpStatus") != 200:
        raise MonidError("Provider did not complete successfully; no retry.")
    if estimate(name, result.get("price"), params) > ceiling:
        raise MonidError("Run price exceeds probe ceiling.")
    billing = result.get("billing") or {}
    if not isinstance(billing, dict):
        raise MonidError("Invalid billing telemetry.")
    costs = []
    if "reportedCost" in billing:
        costs.append(usd(billing["reportedCost"], billing=True))
    if result.get("cost") is not None:
        costs.append(usd(result["cost"], billing=True))
    if not costs or any(c > ceiling or c != costs[0] for c in costs):
        raise MonidError("Missing or excessive reported cost; stop further probes.")
    if not isinstance(result.get("output"), dict):
        raise MonidError("Unexpected output shape; inspect preview manually.")
    print(f"PASS: completed; verified reported cost USD {costs[0]}.")
    return True


def read_run(key, run_id):
    if not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", run_id):
        raise MonidError("Invalid run ID.")
    req = Request(f"{BASE_URL}/v1/runs/{run_id}",
                  headers={"Authorization": "Bearer " + key}, method="GET")
    try:
        with build_opener(NoRedirect()).open(req, timeout=40) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise MonidError("Run response too large.")
        result = json.loads(raw)
    except HTTPError as exc:
        raise MonidError(f"Monid HTTP {exc.code}.") from None
    except (URLError, TimeoutError, ValueError):
        raise MonidError("Monid status lookup failed.") from None
    if not isinstance(result, dict) or result.get("runId") != run_id:
        raise MonidError("Run identity mismatch.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=PROBES)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--execute", action="store_true")
    action.add_argument("--run-id", help="Read an existing run without executing a provider")
    args = parser.parse_args()
    key = dotenv_values(Path(__file__).resolve().parents[1] / ".env").get("MONID_API_KEY")
    if not key:
        print("Configure MONID_API_KEY in backend/.env.", file=sys.stderr)
        return 1
    try:
        if args.run_id:
            report(args.provider, read_run(key, args.run_id))
        else:
            probe(MonidClient(key=key), args.provider, args.execute)
    except MonidError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
