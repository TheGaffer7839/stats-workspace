"""Run: python backend/breakpoint/test_breakpoint.py"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import breakpoint as bp  # noqa: E402

rng = np.random.default_rng(7)

# A dig answer: long rows with source columns, one thing over 20 years, flat then rising.
years = list(range(2000, 2020))
vals = [10 + rng.normal(0, 0.3) for _ in range(10)] + [10 + 2 * i + rng.normal(0, 0.3) for i in range(10)]
dig = {"columns": ["thing", "date", "value", "unit", "source", "quote", "url", "low", "high", "raw_value"],
       "rows": [["x", str(y), f"{v:.2f}", "%", "s", "q", "u", None, None, f"{v:.2f}"] for y, v in zip(years, vals)]}
o = bp.offers(dig)
assert o["columns"]["time"] == "date" and o["columns"]["numbers"] == ["value"], o["columns"]
ids = [x["id"] for x in o["offers"]]
assert "breakpoint|value|" in ids and "trend|value|" in ids and "change|value|" in ids, ids
r = bp.run(dig, "breakpoint|value|")
assert r["ok"] and abs(r["numbers"]["at"] - 2010) <= 1 and r["numbers"]["p"] < 0.05, r
assert r["data"] == "solid"
r = bp.run(dig, "change|value|")
assert r["numbers"]["yearly_rate"] > 0 and "doubles" in r["sentence"], r

# Thin data is still worked on: two points give a change, a trend says what it needs.
two = {"columns": ["date", "value"], "rows": [["2010", 5], ["2020", 10]]}
r = bp.run(two, "change|value|")
assert r["ok"] and r["data"] in ("thin", "solid"), r
assert "doubles every 10" in r["sentence"], r["sentence"]
r = bp.run(two, "trend|value|")
assert r["data"] == "too_few" and "at least 3" in r["sentence"], r

# Posts: platform x label split, likes by label, share over days. No text or author is needed.
plat = rng.choice(["reddit", "tiktok", "x"], 120)
label = np.where((plat == "tiktok") & (rng.random(120) < 0.8) | (rng.random(120) < 0.4), "agree", "disagree")
likes = np.where(label == "agree", rng.lognormal(3, 1, 120), rng.lognormal(2, 1, 120)).round()
days = [f"2026-12-{10 + i % 8:02d}" for i in range(120)]
posts = {"columns": ["platform", "label", "likes", "posted_at", "text", "author"],
         "rows": [[p, l, float(k), d, "never read", "never read"] for p, l, k, d in zip(plat, label, likes, days)]}
o = bp.offers(posts)
assert o["columns"]["groups"] == ["platform", "label"] and o["columns"]["time"] == "posted_at", o["columns"]
ids = [x["id"] for x in o["offers"]]
assert "split|platform|label" in ids and "two_groups|likes|label" in ids and "share_trend|label" in ids, ids
r = bp.run(posts, "split|platform|label")
assert r["ok"] and r["numbers"]["p"] < 0.05 and "G-square" in " ".join(r["steps"]), r
r = bp.run(posts, "two_groups|likes|label")
assert r["ok"] and "Mann-Whitney" in " ".join(r["steps"]) and r["sentence"].startswith("agree is higher"), r
assert "never read" not in str(bp.run(posts, "share_trend|label"))

# Relationship with elasticity, and Benford on a natural long list.
xs = rng.lognormal(3, 1, 60)
rel = {"columns": ["income", "spend"], "rows": [[float(a), float(a * 0.5 * rng.lognormal(0, 0.1))] for a in xs]}
r = bp.run(rel, "relationship|income|spend")
assert r["numbers"]["r"] > 0.8 and abs(r["numbers"]["elasticity"] - 1) < 0.15 and "not proof" in r["sentence"], r
nat = {"columns": ["amount"], "rows": [[float(v)] for v in rng.lognormal(5, 2.5, 800)]}
assert "benford|amount" in [x["id"] for x in bp.offers(nat)["offers"]]
assert "follow Benford" in bp.run(nat, "benford|amount")["sentence"]
fake = {"columns": ["amount"], "rows": [[float(v)] for v in rng.uniform(500, 999, 400)] + [[1.0], [10000.0]]}
assert "stray" in bp.run(fake, "benford|amount")["sentence"]

# A single share.
s = bp.share(68, 110)
assert s["data"] == "solid" and s["numbers"]["p"] < 0.05 and 0.52 < s["numbers"]["low"] < 0.53, s
assert bp.share(2, 3)["data"] == "too_few"

# Unknown or broken requests never raise.
assert bp.run(posts, "nope|x")["ok"] is False
assert bp.run(posts, "two_groups|missing|label")["ok"] is False
print("PASS breakpoint: kinds detected, thin data worked on, tests computed, posts' text never used")

# ---- Round 5: decimals survive however the cell is written; a matched table gets the paired comparison.
for cell, want in [("$2.769", 2.769), ("US$1.29/gal", 1.29), ("2.50 EUR", 2.5), ("12.5 g", 12.5), ("1,234.5", 1234.5),
                   ("2,50 €", 2.5), ("1.2 million", 1.2e6), ("−0.75%", -0.75), (3.49, 3.49)]:
    assert abs(bp._num(cell) - want) < 1e-9, (cell, bp._num(cell))
for cell in ["2010-06-30", "3-5", "1,2,3", "Q1 2024", "", None, "n/a"]:
    assert bp._num(cell) is None, (cell, bp._num(cell))
prices = {"columns": ["year", "price"], "rows": [[str(2010 + i), f"US${v}/gal"] for i, v in enumerate([1.29, 4.15, 2.07, 2.31, 3.6])]}
r = bp.run(prices, "change|price|")
assert r["numbers"]["first"] == 1.29 and r["numbers"]["last"] == 3.6 and not r.get("rounded"), r
assert r["chart"]["start"] == [2010.0, 1.29] and len(r["chart"]["fit"]) == 5, r["chart"]
whole = {"columns": ["year", "price (USD)"], "rows": [[str(2010 + i), v] for i, v in enumerate([1, 4, 2, 2, 3])]}
r = bp.run(whole, "change|price (USD)|")
assert r.get("rounded") and "rounded data" in r["data_note"], r
counts = {"columns": ["year", "goals"], "rows": [[str(2010 + i), v] for i, v in enumerate([1, 4, 2, 2, 3])]}
assert not bp.run(counts, "change|goals|").get("rounded")

paired = {"columns": ["measure", "unit", "Lentils", "Chickpeas"],
          "rows": [["Protein", "g", "9.0", "8.9"], ["Fiber", "g", "7.9", "7.6"], ["Energy", "kcal", "116", "164"],
                   ["Iron", "mg", "3.3", "2.9"], ["Fat", "g", "0.4", "2.6"]]}
o = bp.offers(paired)
assert [x["id"] for x in o["offers"]] == ["paired|Lentils|Chickpeas"], o
r = bp.run(paired, "paired|Lentils|Chickpeas")
assert r["ok"] and r["numbers"]["a_leads"] == 3 and r["numbers"]["b_leads"] == 2, r["numbers"]
assert "wilcoxon_p" in r["numbers"] and "sign_p" in r["numbers"], r["numbers"]
c = r["chart"]
assert c["kind"] == "butterfly" and c["score"] == {"Lentils": 3, "Chickpeas": 2, "tie": 0}, c["score"]
assert {row["unit"] for row in c["rows"]} == {"g", "kcal", "mg"} and c["rows"][2]["lead"] == "Chickpeas", c["rows"]
energy = next(b for b in c["bases"] if "kcal" in b["name"])
prot = next(x for x in energy["rows"] if x["measure"] == "Protein")
assert abs(prot["a"] - 9.0 / 116 * 100) < 1e-9 and prot["lead"] == "Lentils", prot
one = bp.run({"columns": ["measure", "A", "B"], "rows": [["Speed", "3", "4"]]}, "paired|A|B")
assert one["ok"] and one["data"] == "too_few", one

share = bp.share(30, 80)
assert share["chart"]["kind"] == "share" and share["chart"]["low"] < share["chart"]["share"] < share["chart"]["high"]
assert bp._num("2\\.715") == 2.715 and bp._num("3\\.820 USD") == 3.82, "markdown-escaped decimals survive"
print("PASS round 5: decimals, rounded flag, paired comparison, share chart")

def compare(values):
    table = {"columns": ["group", "rate"], "rows": values}
    return bp.run(table, "two_groups|rate|group" if len(values) == 2 else "many_groups|rate|group")

single = compare([["A", "0%"], ["B", "2.75%"]])
assert single["sentence"].startswith("B is higher than A by 2.75 percentage points"), single
assert single["chart"]["kind"] == "box" and "p" not in single["numbers"]
assert all("1 values" not in step and "Ratio:" not in step for step in single["steps"])
many = compare([["A", "$2"], ["B", "$4.20"], ["C", "$2.5"]])
assert "$2.2" in many["sentence"] and many["chart"]["groups"]["C"] == [2.5], many
assert "same" in compare([["A", 0], ["B", 0]])["sentence"]
assert bp.run(two, "trend|value|")["chart"] == {"kind": "sample", "count": 2, "minimum": 3}
assert "percentage points below" in bp.share(1, 10)["sentence"]
print("PASS round 6: units, gaps, ties and limited samples")
