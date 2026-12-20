import assert from "node:assert/strict";
import {labelFigures, isLabelled, matchedTable, pairedTable, inText, keyOf, headlineValue} from "../src/lib/figureLabels.ts";

const f = s => labelFigures(s).map(x => [x.value, x.unit, x.measure, x.ratio]);
// Units, measures and ratios are read from the words around each number.
assert.deepEqual(f("Canned chickpeas are reported at 6.3 g protein, 5.7 g dietary fibre and 474 kJ per 100 g."),
  [[6.3, "g", "protein", null], [5.7, "g", "dietary fibre", null], [474, "kj/100 g", "energy", null]]);
assert.deepEqual(f("Life expectancy was 84.04 years in Japan."), [[84.04, "years", "life expectancy", null]]);
assert.deepEqual(f("The price rose to $2.94/gal in 2026"), [[2.94, "$/gal", "price", null], [2026, "", "", null]]);
const rr = labelFigures("did not differ (RR 0.99, 95% CI 0.84–1.16) for serious adverse events");
assert.equal(rr.length, 1); assert.equal(rr[0].ratio, "risk ratio"); assert.deepEqual(rr[0].range, [0.84, 1.16]);
// "in March" is not inches; movement words and "per dozen" are not measures.
assert.equal(labelFigures("peaked at $6.227 in March 2025").filter(isLabelled).length, 0);
assert.equal(labelFigures("the average price for eggs, grade A, large, per dozen was $2.301 in Nov. 2026").filter(isLabelled).length, 0);
assert.deepEqual(f("The average price was $2.47 in 2015")[0], [2.47, "$", "average price".replace("average ", ""), null]);
// Bare numbers stay unlabelled, so a card leads with its sentence.
assert.equal(labelFigures("496 · 12.81 in this four-week trial").filter(isLabelled).length, 0);
assert.ok(isLabelled(labelFigures("a meta-analysis of 39 trials")[0]));
assert.equal(keyOf("Dietary fibre"), keyOf("dietary fiber"));

// "A vs B" across measures: one row per measure, one column per thing, units never mixed.
const line = "Cooked lentils vs chickpeas per 100 g: 116 vs 164 kcal, 9 vs 8.9 g protein, 7.9 vs 7.6 g fiber, 3.3 vs 2.9 mg iron [Lentils vs Chickpeas].";
const other = "Per 100 g raw, green/brown lentils provide 307 kcal, 25.1 g protein and 11.1 mg iron, while chickpeas provide 341 kcal, 21.3 g protein and 5.5 mg iron.";
const m = matchedTable(["lentils", "chickpeas"], [line, other]);
assert.deepEqual(m.things, ["lentils", "chickpeas"]);
const row = k => m.rows.find(r => r.measure === k);
assert.deepEqual(row("energy"), {measure: "energy", unit: "kcal", values: {lentils: 116, chickpeas: 164}});
assert.deepEqual(row("protein").values, {lentils: 9, chickpeas: 8.9});
assert.deepEqual(row("iron"), {measure: "iron", unit: "mg", values: {lentils: 3.3, chickpeas: 2.9}});
assert.deepEqual(pairedTable(m).columns, ["measure", "unit", "lentils", "chickpeas"]);
// Guard: every value in the table is written in a text it came from.
for (const r of m.rows) for (const v of Object.values(r.values)) assert.ok([line, other].some(t => inText(v, t)), v);
// A second domain, written thing-first.
const cars = matchedTable(["Model A", "Model B"], ["Model A reaches a top speed of 155 mph and a range of 310 miles, while Model B has a top speed of 140 mph and a range of 358 miles."]);
assert.deepEqual(cars.rows.map(r => [r.measure, r.unit, r.values["Model A"], r.values["Model B"]]),
  [["top speed", "mph", 155, 140], ["range", "miles", 310, 358]]);
// Different sentences may be on different bases (cooked vs dry): never paired up.
const mixed = matchedTable(["lentils", "chickpeas"], ["Dry lentils have 24.6 g protein and 352 kcal.", "Cooked chickpeas have 9 g protein and 164 kcal."]);
assert.equal(mixed, null);
const paren = matchedTable(["lentils", "chickpeas"], ["Cooked, lentils have fewer calories (116 vs 164 kcal) and more iron (3.3 vs 2.9 mg), with protein (9.0 vs 8.9 g) nearly tied."]);
assert.deepEqual(paren.rows.map(r => [r.measure, r.values.lentils, r.values.chickpeas]), [["energy", 116, 164], ["iron", 3.3, 2.9], ["protein", 9, 8.9]]);
// A third domain, written "A leads X at n versus m for B".
const prius = matchedTable(["Toyota Prius", "Honda Civic Hybrid"], ["Prius leads fuel economy at 57 mpg combined versus 49 for Civic Hybrid, and cargo at 24 cu ft versus 14.8 cu ft."]);
assert.deepEqual(prius?.rows.map(r => [r.measure, r.unit, ...Object.values(r.values)]), [["fuel economy", "mpg", 57, 49], ["cargo", "cu ft", 24, 14.8]]);
assert.equal(headlineValue("57.0 mpg / hp / cu ft"), null);
// Nothing to match: no table.
assert.equal(matchedTable(["x", "y"], ["Nothing here has numbers."]), null);
// The headline stat is one value with its own unit, or nothing.
assert.equal(headlineValue("277.0 g protein; kcal"), null);
assert.equal(headlineValue("9 g and 164 kcal"), null);
assert.equal(headlineValue("$4.06/gal"), "$4.06/gal");
assert.equal(headlineValue("84.04 years"), "84.04 years");
console.log("PASS figure labels: units, measures, ratios, vs-pairs, matched table guard");
