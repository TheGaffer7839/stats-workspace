"""Explore Monid tool metadata without executing provider calls.

Run from the repository root:
    backend/.venv/bin/python backend/scripts/monid_audit.py
    backend/.venv/bin/python backend/scripts/monid_audit.py --inspect PROVIDER ENDPOINT
"""
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence.monid import MonidClient, MonidError, is_free

QUERIES = (
    "Historical sports player and team game statistics structured observations with dates and numeric measures",
    "Public historical time series economic demographic climate or energy data with observation dates and units",
    "Search authoritative web sources and fetch full source text with explicit numeric facts and source URLs",
    "Official software and streaming service subscription plan prices billing periods and features by country",
)


def discover(client, query, limit):
    result = client.request("/v1/discover", {"query": query, "limit": limit})
    print(f"\nQUERY: {query}")
    for item in result.get("results", [])[:limit]:
        if not isinstance(item, dict):
            continue
        price = item.get("price")
        latency = (item.get("metrics") or {}).get("runTimeMs") or {}
        print(f"  {item.get('provider')} {item.get('endpoint')}"
              f" | {'FREE' if is_free(price) else 'PAID/UNKNOWN'}"
              f" | score={item.get('score')} | p50={latency.get('p50', '?')}ms")
        print(f"    {str(item.get('description', ''))[:350]}")
        print(f"    price: {json.dumps(price, ensure_ascii=False)}")
    if not result.get("results"):
        print("  No candidates returned.")


def inspect(client, provider, endpoint):
    details = client.request("/v1/inspect", {"provider": provider, "endpoint": endpoint})
    # Only show metadata relevant to evaluating a provider, not response hints.
    fields = ("provider", "endpoint", "description", "summary", "method", "price",
              "input", "metrics", "limits", "docUrl")
    print(json.dumps({k: details[k] for k in fields if k in details},
                     indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--query", action="append", help="Custom discovery query (repeatable)")
    group.add_argument("--inspect", nargs=2, metavar=("PROVIDER", "ENDPOINT"))
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 11))
    args = parser.parse_args()
    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    key = values.get("MONID_API_KEY")
    if key is None:
        key = os.environ.get("MONID_API_KEY")
    if not key:
        print("Configure MONID_API_KEY in backend/.env.", file=sys.stderr)
        return 1
    client = MonidClient(key=key)
    print("Metadata only: discover/inspect. No provider execution.")
    try:
        if args.inspect:
            inspect(client, *args.inspect)
        else:
            for query in args.query or QUERIES:
                discover(client, query, args.limit)
    except MonidError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
