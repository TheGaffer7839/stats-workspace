import assert from "node:assert/strict";
import {explorable} from "../src/app/brain/explore.ts";

// Same payload contract as backend/tests/test_facts_first.py.
const data = {
  columns: ["thing", "date", "value", "unit", "source", "quote", "url", "low", "high", "raw_value"],
  rows: [
    ["Cityx", "2018", 23.5e6, "", "A", "", "", null, null, "some 23.5 million"],
    ["Cityx", "2025", 19e6, "", "B", "between 17 and 21 million", "", 17e6, 21e6, "between 17 and 21 million"],
    ["Cityx", "2022", 28e6, "", "C", "", "", null, null, "roughly 28 million"],
  ],
};
for (const kind of [undefined, null, "bars"]) {
  const ex = explorable(data, kind);
  assert.equal(ex.mode, "compare");
  assert.equal(ex.spreadOf, "Cityx");
  const p = ex.series.find(s => s.thing.includes("2025")).points[0];
  assert.deepEqual([p.y, p.low, p.high, p.raw], [19e6, 17e6, 21e6, "between 17 and 21 million"]);
}
const series = explorable(data, "line");
assert.equal(series.mode, "time");
assert.deepEqual(series.series[0].points.map(p => p.x), [2018, 2022, 2025]);
assert.equal(series.series[0].points[2].low, 17e6);

const old = {columns: data.columns.slice(0, 7), rows: data.rows.map(r => r.slice(0, 7))};
assert.equal(explorable(old).mode, "compare");
assert.equal(explorable(old).series[1].points[0].low, undefined, "must not guess from quote");
const bad = {...data, rows: data.rows.map(r => [...r])};
bad.rows[1][7] = 20e6; // excludes actual value; refuse inconsistent metadata
assert.equal(explorable(bad).series[1].points[0].low, undefined);
const duplicate = {...old, rows: [old.rows[0], old.rows[0]]};
assert.equal(new Set(explorable(duplicate).series.map(s => s.thing)).size, 2);
console.log("PASS explicit trend authorization, verified range bounds, legacy compatibility, invalid bounds, distinct reading labels");
