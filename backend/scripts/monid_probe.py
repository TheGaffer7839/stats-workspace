"""One paid, explicitly selected Monid call; never used by the web application."""
import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence.monid import MonidClient, MonidError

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


def usd(amount):
    if not isinstance(amount, dict) or amount.get("currency") != "USD":
        raise MonidError("Missing USD amount.")
    try:
        value = Decimal(str(amount.get("value")))
    except (InvalidOperation, ValueError):
        raise MonidError("Invalid price.") from None
    if not value.is_finite() or value < 0:
        raise MonidError("Invalid price.")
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
    print(json.dumps(preview({k: result.get(k) for k in
                             ("runId", "status", "price", "billing", "cost", "output")}),
                     indent=2, ensure_ascii=False))
    if result.get("status") != "COMPLETED" or result.get("providerResponse", {}).get("httpStatus") != 200:
        raise MonidError("Provider did not complete successfully; no retry.")
    billing = result.get("billing") or {}
    costs = [obj[k] for obj, k in ((billing, "reportedCost"), (result, "cost")) if k in obj]
    if not costs or any(usd(c) > ceiling for c in costs):
        raise MonidError("Missing or excessive reported cost; stop further probes.")
    if not isinstance(result.get("output"), dict):
        raise MonidError("Unexpected output shape; inspect preview manually.")
    print("PASS: completed with bounded reported cost.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=PROBES)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    key = dotenv_values(Path(__file__).resolve().parents[1] / ".env").get("MONID_API_KEY")
    if not key:
        print("Configure MONID_API_KEY in backend/.env.", file=sys.stderr)
        return 1
    try:
        probe(MonidClient(key=key), args.provider, args.execute)
    except MonidError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
