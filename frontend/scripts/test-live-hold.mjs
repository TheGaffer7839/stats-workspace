// Run: node scripts/test-live-hold.mjs  (Node 22+ strips the types)
import assert from "node:assert/strict";
const {hold, RUNS_TO_CHANGE} = await import("../src/app/api/live/hold.ts");

const src = [{title: "s", url: "https://e.org"}];
const f = (verdict, text = verdict, data = null) => ({verdict, text, open: [], sources: src, data});
assert.equal(RUNS_TO_CHANGE, 2);
let k = hold(undefined, f("contradicted"));
assert.equal(k.verdict, "contradicted");
k = hold(k, f("inconclusive", "x", {columns: ["a"], rows: [[1]]}));
assert.equal(k.verdict, "contradicted", "one disagreeing run is held");
assert.deepEqual(k.pending.verdict, "inconclusive");
assert.equal(k.data.rows.length, 1, "data moves to the newest run");
k = hold(k, f("contradicted"));
assert.equal(k.pending, null, "a run that agrees clears the pending one");
k = hold(hold(k, f("mixed")), f("inconclusive"));
assert.equal(k.verdict, "contradicted", "two different disagreeing runs do not change it");
k = hold(k, f("inconclusive"), "t");
assert.equal(k.verdict, "inconclusive", "two runs in a row on the same new verdict change it");
assert.equal(k.text, "inconclusive");
const empty = hold(k, {...f("supported"), sources: []});
assert.equal(empty.verdict, "inconclusive", "a run that found nothing changes nothing");
console.log("PASS live hold: one run is held, two in a row change the verdict");
