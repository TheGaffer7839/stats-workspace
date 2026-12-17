"""Run from backend with uv run python scripts/model_smoke.py."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from llm.client import Client, ProviderError
from llm.planning import make_plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=15,
        help="Maximum seconds per check including retries",
    )
    args = parser.parse_args()
    client = Client()

    def plain():
        text = client.complete(
            [{"role": "user", "content": 'Return only this JSON object: {"ok":true}'}]
        )
        if json.loads(text) != {"ok": True}:
            raise ValueError("Unexpected JSON object")

    def plan():
        df = pd.DataFrame({"height": [160, 168, 171, 179]})
        item = make_plan(
            client, "Summarize the height column descriptively without inference.", df
        )
        if item.candidates[0].method != "describe":
            raise ValueError("Expected describe as top candidate")

    times = []
    passed = True
    for name, check in [("Plain JSON", plain), ("Plan", plan)]:
        start = perf_counter()
        try:
            check()
        except (ProviderError, ValueError) as exc:
            passed = False
            print(f"FAIL {name} — {exc}")
        else:
            print(f"PASS {name}")
        times.append(perf_counter() - start)
    latency = passed and max(times) <= args.max_seconds
    print(
        f"{'PASS' if latency else 'FAIL'} Latency — JSON {times[0]:.3f}s, Plan {times[1]:.3f}s, limit {args.max_seconds:g}s each"
    )
    return 0 if latency else 1


if __name__ == "__main__":
    sys.exit(main())
