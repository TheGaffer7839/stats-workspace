"""Compare World Bank's bulk response, our adapter and a per-country request.

Public endpoints only; no Monid, LLM, or secrets. Run on a networked machine.
Passing proves consistency with the upstream API, not independent accuracy.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sources import SourceFetchError, default_http_get, fetch_entry

YEAR = 2024
INDICATOR = "SP.POP.TOTL"
COUNTRIES = ("PRT", "GRC")


def observations(body):
    selected = {}
    for row in body[1] or []:
        code = row.get("countryiso3code")
        if (code in COUNTRIES and str(row.get("date")) == str(YEAR)
                and row.get("indicator", {}).get("id") == INDICATOR
                and row.get("value") is not None):
            if code in selected:
                raise ValueError(f"Duplicate observation: {code} {YEAR}")
            selected[code] = row["value"]
    return selected


def audit(http=default_http_get):
    bulk = {}

    def recorded(url):
        status, body = http(url)
        if status == 200 and f"/indicator/{INDICATOR}?" in url and body:
            bulk.update(observations(body))
        return status, body

    result = fetch_entry("world-bank", {"year": YEAR, "indicator": INDICATOR}, recorded)
    adapted = {r["iso3"]: r["value"] for row in result.rows
               for r in [dict(zip(result.columns, row))]
               if r["iso3"] in COUNTRIES}
    print("Bulk URL:", result.meta.get("url"))
    print("Updated:", result.meta.get("updated"))
    print(f"{YEAR} | {INDICATOR} | people")
    ok = True
    for code in COUNTRIES:
        url = f"https://api.worldbank.org/v2/country/{code}/indicator/{INDICATOR}?format=json&date={YEAR}"
        status, body = http(url)
        direct = observations(body).get(code) if status == 200 and body else None
        values = (bulk.get(code), adapted.get(code), direct)
        match = all(v is not None for v in values) and len(set(values)) == 1
        print(f"{code}: bulk={values[0]} adapter={values[1]} direct={values[2]} | {'MATCH' if match else 'MISMATCH'}")
        print("  Source:", url)
        ok = ok and match
    return ok


if __name__ == "__main__":
    try:
        sys.exit(0 if audit() else 1)
    except (SourceFetchError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"Audit could not complete: {exc}")
        sys.exit(1)
