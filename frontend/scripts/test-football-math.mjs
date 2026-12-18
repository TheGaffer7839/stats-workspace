import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const module = { exports: {} };
new Function(
  "exports", "module",
  ts.transpileModule(readFileSync(new URL("../src/app/football-math.ts", import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText,
)(module.exports, module);
const {
  gridPoint, blend, tierMix, isFootballQuestion, weightLabel, formatPct, formatPp, formatCutoff,
} = module.exports;

const close = (actual, expected, eps = 1e-12) =>
  assert.ok(Math.abs(actual - expected) < eps, `${actual} != ${expected}`);

// Values written by backend/evidence/football.py from the StatsBomb pack.
const tiers = [
  { id: 0, label: "Top 6" },
  { id: 1, label: "Middle 8" },
  { id: 2, label: "Bottom 6" },
];
const p42_5 = {
  threshold: 42.5,
  above: { n: 545, wins: 202, rate: 0.3706422018348624 },
  below: { n: 215, wins: 71, rate: 0.3302325581395349 },
  raw_gap: 0.0404096436953275,
  tiers: [
    { id: 0, label: "Top 6", above: { n: 132, wins: 23 }, below: { n: 96, wins: 24 } },
    { id: 1, label: "Middle 8", above: { n: 221, wins: 73 }, below: { n: 83, wins: 32 } },
    { id: 2, label: "Bottom 6", above: { n: 192, wins: 106 }, below: { n: 36, wins: 15 } },
  ],
  equal: { above: 0.35221416655240184, below: 0.3507362784471218, gap: 0.001477888105280026 },
  crossing_weight: null,
};
const p50 = {
  threshold: 50,
  above: { n: 382, wins: 142, rate: 0.3717277486910995 },
  below: { n: 378, wins: 131, rate: 0.34656084656084657 },
  raw_gap: 0.025166902130252914,
  tiers: [
    { id: 0, label: "Top 6", above: { n: 78, wins: 10 }, below: { n: 150, wins: 37 } },
    { id: 1, label: "Middle 8", above: { n: 153, wins: 50 }, below: { n: 151, wins: 55 } },
    { id: 2, label: "Bottom 6", above: { n: 151, wins: 82 }, below: { n: 77, wins: 39 } },
  ],
  equal: { above: 0.33268295714731244, below: 0.37246619458539987, gap: -0.039783237438087454 },
  crossing_weight: 0.387480339495997,
};
const p60 = {
  threshold: 60,
  above: { n: 183, wins: 64, rate: 0.34972677595628415 },
  below: { n: 577, wins: 209, rate: 0.36221837088388215 },
  raw_gap: -0.012491594927597997,
  tiers: [
    { id: 0, label: "Top 6", above: { n: 35, wins: 6 }, below: { n: 193, wins: 41 } },
    { id: 1, label: "Middle 8", above: { n: 70, wins: 20 }, below: { n: 234, wins: 85 } },
    { id: 2, label: "Bottom 6", above: { n: 78, wins: 38 }, below: { n: 150, wins: 83 } },
  ],
  equal: { above: 0.31477411477411477, below: 0.3763388099139394, gap: -0.061564695139824675 },
  crossing_weight: null,
};
const p64 = {
  ...p60,
  threshold: 64,
  above: { n: 120, wins: 44, rate: 0.36666666666666664 },
  below: { n: 640, wins: 229, rate: 0.3578125 },
  equal: { above: 0.33013145247187803, below: 0.3677928555275874, gap: -0.03766140305570938 },
  raw_gap: 0.008854166666666666,
  crossing_weight: 0.1903484514865013,
};
const grid = { min: 42.5, max: 64, step: 0.5, points: [] };
for (let i = 0; i <= 43; i++) grid.points.push({ threshold: 42.5 + i * 0.5 });
grid.points[0] = p42_5;
grid.points[15] = p50; // 50
grid.points[35] = p60; // 60
grid.points[43] = p64; // 64

// gridPoint lookup on and off the grid.
assert.equal(gridPoint(grid, 50), p50);
assert.equal(gridPoint(grid, 42.5), p42_5);
assert.equal(gridPoint(grid, 64), p64);
assert.throws(() => gridPoint(grid, 50.2));
assert.throws(() => gridPoint(grid, 65));
assert.throws(() => gridPoint({ min: 0, max: 1, step: 0.5, points: [] }, 0));

// 50% majority: raw says more possession wins, equal tiers reverses it.
const raw50 = blend(p50, 0);
assert.equal(raw50.weight, 0);
close(raw50.above, 142 / 382);
close(raw50.below, 131 / 378);
close(raw50.gap, 142 / 382 - 131 / 378);
assert.equal(raw50.leader, "above");
const equal50 = blend(p50, 1);
close(equal50.above, p50.equal.above);
close(equal50.below, p50.equal.below);
close(equal50.gap, p50.equal.gap);
assert.equal(equal50.leader, "below");
// Blending linearly ties at the recorded crossing weight and stays in bounds.
const tie = blend(p50, p50.crossing_weight);
assert.equal(tie.leader, "tied");
close(tie.gap, 0, 1e-15);
close(tie.above, tie.below, 1e-15);
for (let i = 0; i <= 100; i++) {
  const view = blend(p50, i / 100);
  const expectedAbove = view.weight === 0 || view.weight === 1
    ? (view.weight ? equal50.above : raw50.above)
    : p50.above.rate + view.weight * (p50.equal.above - p50.above.rate);
  close(view.above, expectedAbove);
  assert.ok(view.above >= Math.min(p50.above.rate, p50.equal.above) - 1e-15);
  assert.ok(view.above <= Math.max(p50.above.rate, p50.equal.above) + 1e-15);
}
assert.equal(blend(p50, -0.5).weight, 0);
close(blend(p50, -0.5).gap, raw50.gap);
assert.equal(blend(p50, 5).weight, 1);
close(blend(p50, 5).gap, equal50.gap);
assert.throws(() => blend(p50, NaN));

// 60% cutoff: raw itself reverses (less possession wins), both weightings agree.
const raw60 = blend(p60, 0);
assert.equal(raw60.leader, "below");
assert.ok(raw60.gap < 0);
assert.equal(p60.crossing_weight, null);
assert.equal(blend(p60, 1).leader, "below");

// 42.5% cutoff: the tier adjustment flips toward more possession, no tie weight.
assert.equal(blend(p42_5, 0).leader, "above");
assert.equal(blend(p42_5, 1).leader, "above");
assert.ok(blend(p42_5, 1).gap > 0);

// 64% cutoff: positive raw gap and negative adjusted gap cross at 19.0%.
assert.ok(blend(p64, 0).gap > 0);
assert.ok(blend(p64, 1).gap < 0);
close(blend(p64, p64.crossing_weight).gap, 0, 1e-15);
assert.equal(blend(p64, p64.crossing_weight).leader, "tied");

// Synthetic exact tie and missing equal tiers fall back to raw rates.
const tied = { ...p50, equal: { above: 0.4, below: 0.4, gap: 0 } };
assert.equal(blend(tied, 1).leader, "tied");
const inverted = { ...p50, equal: { above: 0.33, below: 0.33 + p50.raw_gap, gap: -p50.raw_gap } };
assert.equal(blend(inverted, 0.5).leader, "tied");
const noEqual = { ...p50, equal: null };
close(blend(noEqual, 0.5).gap, p50.raw_gap);
close(blend(noEqual, 1).above, p50.above.rate);

// Tier mix shares sum to 1 and use the side's total team-matches.
const aboveMix = tierMix(p50, "above");
assert.deepEqual(aboveMix.map(t => t.id), [0, 1, 2]);
assert.deepEqual(aboveMix.map(t => t.n), [78, 153, 151]);
close(aboveMix.reduce((s, t) => s + t.share, 0), 1);
close(aboveMix[0].share, 78 / 382);
close(aboveMix[1].share, 153 / 382);
close(aboveMix[2].share, 151 / 382);
const belowMix = tierMix(p50, "below");
assert.deepEqual(belowMix.map(t => t.n), [150, 151, 77]);
close(belowMix.reduce((s, t) => s + t.share, 0), 1);
assert.ok(aboveMix[2].share > belowMix[2].share);

// Formatting helpers.
assert.equal(formatPct(0.3717277486910995), "37.2%");
assert.equal(formatPct(0.3717277486910995, 2), "37.17%");
assert.equal(formatPp(0.025166902130252914), "+2.5 pp");
assert.equal(formatPp(-0.039783237438087454), "-4.0 pp");
assert.equal(formatPp(0), "0.0 pp");
assert.equal(formatPp(-0.0000001), "0.0 pp");
assert.equal(formatPp(0.039783237438087454, 2), "+3.98 pp");
assert.equal(formatCutoff(50), "50.0%");
assert.equal(formatCutoff(64.5), "64.5%");
assert.equal(weightLabel(0), "0%");
assert.equal(weightLabel(0.387480339495997), "38.7%");
assert.equal(weightLabel(0.4), "40%");
assert.equal(weightLabel(1), "100%");

// Football intent routing.
for (const q of [
  "Does having more possession make a football team more likely to win?",
  "Do teams that complete more passes win more matches?",
  "Is possession share associated with winning in the Premier League?",
  "Premier League: does more possession win games?",
]) assert.equal(isFootballQuestion(q), true, q);
for (const q of [
  "Who had the higher batting average, Derek Jeter or David Justice?",
  "When is an annual subscription cheaper than monthly?",
  "Which airline was more punctual, AA or AW?",
  "Which city has more traffic?",
  "Does more rain cause more traffic accidents?",
]) assert.equal(isFootballQuestion(q), false, q);

console.log("football math checks passed");
