// Node check for the preprocessing simulator: PRD fixture numbers, pipeline
// counts, determinism, validation fields, sweep shape and integrity merge.
// Run: node scripts/test-sim.mjs
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

registerHooks({
  resolve(name, context, next) {
    if (name.startsWith("@/")) {
      return next(new URL("../src/" + name.slice(2) + ".ts", import.meta.url).href, context);
    }
    if (name.startsWith("./") && context.parentURL?.endsWith(".ts")) {
      return next(name + ".ts", context);
    }
    return next(name, context);
  },
});

const {
  parseSimCsv,
  simulateRerun,
  simulateSweep,
  planPreprocessing,
  mergeSimIntegrity,
  isExploratoryRun,
  isSimulatedRun,
  tTwoSidedP,
  tCrit,
  normInv,
  pearsonR,
  SimValidationError,
} = await import("@/lib/sim");
const { emptyPreprocessing } = await import("@/lib/preprocessing");
const { MOCK_SIM_DATASET, MOCK_WELCH_RESULT } = await import("@/data/mockResult");

const close = (a, b, tol, label) =>
  assert.ok(Math.abs(a - b) <= tol, `${label}: expected ${b} ± ${tol}, got ${a}`);

// --- statistics core against known values ---------------------------------
close(tTwoSidedP(1.5667, 6.9808), 0.1613, 0.001, "two-sided t p (PRD fixture)");
close(tTwoSidedP(2.0, 10), 0.0734, 0.001, "two-sided t p (t=2, df=10)");
close(tCrit(0.95, 6.9808), 2.366, 0.01, "t crit 95% df 6.98");
close(tCrit(0.95, 40), 2.0211, 0.01, "t crit 95% df 40");
close(normInv(0.975), 1.95996, 0.001, "norm inv 0.975");
close(pearsonR([1, 2, 3, 4, 5], [2, 4, 5, 4, 5]), 0.7746, 0.001, "pearson r");

// --- fixture rerun with no preprocessing reproduces the PRD Welch numbers --
{
  const child = simulateRerun({
    parent: MOCK_WELCH_RESULT,
    params: {},
    pp: emptyPreprocessing(),
    ds: MOCK_SIM_DATASET,
  });
  assert.equal(child.method, "welch_t");
  assert.ok(isSimulatedRun(child), "child must be labelled frontend.sim");
  assert.equal(child.parent_id, MOCK_WELCH_RESULT.id);
  const diff = child.stats.find((s) => s.name === "mean_difference");
  close(diff.value, 3.0, 1e-9, "fixture mean difference");
  close(child.test.statistic, 1.5667, 0.001, "fixture t");
  close(child.test.df, 6.9808, 0.01, "fixture df");
  close(child.test.p, 0.1613, 0.001, "fixture p");
  close(diff.ci.lower, -1.5304, 0.01, "fixture CI lower");
  close(diff.ci.upper, 7.5304, 0.01, "fixture CI upper");
  assert.ok(child.data_issues.n_input === 9 && child.data_issues.n_used === 9);
  console.log("PASS sim reproduces PRD Welch fixture (diff 3.0, t 1.5667, df 6.9808, p 0.1613)");
}

// --- CSV parse + filter / outlier / transform pipeline ----------------------
{
  const csv = [
    "id,cohort,score",
    "1,2024,70",
    "2,2025,80",
    "3,2025,85",
    "4,2025,200", // outlier on score
    "5,2024,75",
    "6,2025,78",
  ].join("\n");
  const ds = parseSimCsv(csv);
  assert.deepEqual(ds.columns, ["id", "cohort", "score"]);
  assert.equal(ds.numeric.score, true);
  assert.equal(ds.numeric.cohort, true);
  assert.equal(ds.numeric.id, true);

  const pp = emptyPreprocessing();
  pp.filters = [{ column: "cohort", op: "==", value: "2025" }];
  const roles = { value: "score", group: "class" };
  const plan = planPreprocessing(ds, pp, roles);
  assert.equal(plan.nInput, 6);
  assert.equal(plan.nUsed, 4); // cohort 2025 rows
  assert.equal(plan.nDropped, 2);
  assert.equal(plan.steps[0].step, "filter cohort == 2025");

  pp.outliers = { method: "iqr", threshold: 1.5, columns: ["score"] };
  const plan2 = planPreprocessing(ds, pp, roles);
  const outlierStep = plan2.steps.find((s) => s.step.startsWith("outliers"));
  assert.ok(outlierStep, "outlier step present");
  assert.ok(outlierStep.n_before - outlierStep.n_after >= 1, "200 dropped as outlier");

  pp.transforms = [{ column: "score", fn: "log" }];
  const plan3 = planPreprocessing(ds, pp, roles);
  assert.ok(plan3.steps.some((s) => s.step === "transform score → log"));

  // log on a column with a non-positive value → field-pathed validation error
  const bad = parseSimCsv("id,score\n1,-5\n2,3\n3,7\n4,9\n");
  pp.transforms = [{ column: "score", fn: "log" }];
  pp.outliers = null;
  pp.filters = [];
  assert.throws(
    () => planPreprocessing(bad, pp, { value: "score" }),
    (err) => err instanceof SimValidationError && Boolean(err.fields["transforms.0"])
  );
  console.log("PASS pipeline counts (filter/outlier/transform) + field-pathed 422s");
}

// --- bootstrap determinism + exploratory flag; permutation p in [0,1] -------
{
  const pp = emptyPreprocessing();
  pp.resampling = { kind: "bootstrap", n_resamples: 500, seed: 7 };
  const a = simulateRerun({ parent: MOCK_WELCH_RESULT, params: {}, pp, ds: MOCK_SIM_DATASET });
  const b = simulateRerun({ parent: MOCK_WELCH_RESULT, params: {}, pp, ds: MOCK_SIM_DATASET });
  assert.ok(isExploratoryRun(a), "bootstrap run is exploratory");
  const ca = a.stats.find((s) => s.name === "mean_difference").ci;
  const cb = b.stats.find((s) => s.name === "mean_difference").ci;
  assert.equal(ca.lower, cb.lower);
  assert.equal(ca.upper, cb.upper);
  assert.equal(ca.method, "percentile bootstrap");
  assert.ok(a.stats.some((s) => s.note === "bootstrap" && s.name === "bootstrap_p"));

  pp.resampling = { kind: "bootstrap", n_resamples: 500, seed: 8 };
  const c = simulateRerun({ parent: MOCK_WELCH_RESULT, params: {}, pp, ds: MOCK_SIM_DATASET });
  const cc = c.stats.find((s) => s.name === "mean_difference").ci;
  assert.ok(cc.lower !== ca.lower || cc.upper !== ca.upper, "seed change moves the CI");

  pp.resampling = { kind: "permutation", n_resamples: 500, seed: 7 };
  const d = simulateRerun({ parent: MOCK_WELCH_RESULT, params: {}, pp, ds: MOCK_SIM_DATASET });
  const permP = d.stats.find((s) => s.name === "permutation_p").value;
  assert.ok(permP >= 0 && permP <= 1, "permutation p in [0,1]");
  assert.ok(isExploratoryRun(d));
  console.log("PASS bootstrap deterministic per seed, seed change moves CI, permutation p valid");
}

// --- sweep shape -------------------------------------------------------------
{
  const pp = emptyPreprocessing();
  pp.outliers = { method: "iqr", threshold: 1.5, columns: [] };
  const res = simulateSweep({
    parent: MOCK_WELCH_RESULT,
    param: "outlier_threshold",
    values: [1.0, 1.5, 2.0, 2.5],
    pp,
    ds: MOCK_SIM_DATASET,
  });
  assert.equal(res.exploratory, true);
  assert.equal(res.param, "outlier_threshold");
  assert.equal(res.points.length, 4);
  for (const pt of res.points) {
    assert.equal(pt.status, "ok");
    assert.ok(typeof pt.estimate === "number");
    assert.ok(pt.n_used > 0);
  }
  // sweeping without outliers enabled → every point errors, none crash
  const res2 = simulateSweep({
    parent: MOCK_WELCH_RESULT,
    param: "outlier_threshold",
    values: [1.5],
    pp: emptyPreprocessing(),
    ds: MOCK_SIM_DATASET,
  });
  assert.equal(res2.points[0].status, "error");
  console.log("PASS sweep points (estimate/CI/p/n_used, error points, exploratory flag)");
}

// --- integrity merge: confirmed counted, exploratory not ---------------------
{
  const base = {
    family_id: "s1",
    correction_revision: 1,
    family_n: 1,
    session_test_count: 1,
    tests: [
      { hypothesis_id: "h1", run_id: "r1", p: 0.04, bonferroni: 0.04, bh: 0.04 },
    ],
    warnings: [],
  };
  const confirmedChild = simulateRerun({
    parent: MOCK_WELCH_RESULT,
    params: {},
    pp: emptyPreprocessing(),
    ds: MOCK_SIM_DATASET,
  });
  const ppBoot = emptyPreprocessing();
  ppBoot.resampling = { kind: "bootstrap", n_resamples: 200, seed: 1 };
  const bootChild = simulateRerun({
    parent: MOCK_WELCH_RESULT,
    params: {},
    pp: ppBoot,
    ds: MOCK_SIM_DATASET,
  });
  const merged = mergeSimIntegrity(base, [confirmedChild, bootChild]);
  assert.equal(merged.session_test_count, 2, "confirmed sim child counted");
  assert.equal(merged.exploratory_count, 1, "bootstrap not counted, only flagged");
  assert.equal(merged.tests.length, 2);
  assert.ok(!merged.tests.some((t) => t.run_id === bootChild.id));
  assert.ok(merged.tests.every((t) => t.bh >= t.p - 1e-12 && t.bh <= 1));
  console.log("PASS integrity merge counts confirmed tests only");
}

console.log("PASS sim engine");