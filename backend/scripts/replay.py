"""Run from backend with python3 -B scripts/replay.py path/to/response.json > preview.html"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence.comparison import compare_rates
from evidence.tables import parse_tables

run = json.loads(Path(sys.argv[1]).read_text())
if run["status"] != "COMPLETED" or run["providerResponse"]["httpStatus"] != 200:
    raise SystemExit("Expected a successful saved fetch.")
source = run["output"]["results"][0]
data = compare_rates(parse_tables(source["text"])[0])
# The editorial copy and chart scale describe this specific historical record.
if (data["groups"] != ["Derek Jeter", "David Justice"] or
        [(p["label"], p["counts"]) for p in data["periods"]] != [
            ("1995", [[12, 48], [104, 411]]),
            ("1996", [[183, 582], [45, 140]]),
            ("1997", [[190, 654], [163, 495]])]):
    raise SystemExit("The batting records changed. Review the story before publishing.")
data["url"] = source["url"] if source["url"].startswith("https://") else ""
data["date"] = run["completedAt"][:10]
print(Path(__file__).with_name("replay.html").read_text().replace(
    "__DATA__", json.dumps(data).replace("<", "\\u003c")))
