/**
 * Deterministic frontend simulator for the preprocessing contract.
 *
 * Used ONLY while GET /methods does not report `preprocessing_support` (the
 * backend contract has not landed yet). Everything here is plain, seeded,
 * reproducible code — the LLM is never involved and never sees these values.
 * Runs are labelled `frontend.sim@1` in provenance so the UI can mark them.
 * When the backend lands, lib/api.ts switches to the real endpoints and this
 * module stops being used for reruns.
 */

import type {
  DataIssues,
  IntegritySnapshot,
  IntegrityTestEntry,
  Param,
  Preprocessing,
  PreprocessingStep,
  Result,
  Scalar,
  Stat,
  SweepPoint,
  SweepResponse,
  TestBlock,
} from "@/types/result";
import {
  describePreprocessing,
  isPreprocessingActive,
} from "@/lib/preprocessing";

// ---------------------------------------------------------------------------
// Dataset in memory
// ---------------------------------------------------------------------------

export interface SimDataset {
  columns: string[];
  rows: (string | number | null)[][];
  numeric: Record<string, boolean>;
}

/** Minimal CSV parse: comma-separated, optional double quotes, no embedded
 * commas in values. The demo dataset and the backend's own parser agree on
 * this shape; anything fancier is out of scope for the simulator. */
export function parseSimCsv(text: string): SimDataset {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);
  if (lines.length === 0) throw new Error("CSV is empty");
  const splitLine = (line: string): string[] => {
    const out: string[] = [];
    let cur = "";
    let quoted = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (quoted) {
        if (ch === '"') {
          if (line[i + 1] === '"') {
            cur += '"';
            i++;
          } else quoted = false;
        } else cur += ch;
      } else if (ch === '"') quoted = true;
      else if (ch === ",") {
        out.push(cur);
        cur = "";
      } else cur += ch;
    }
    out.push(cur);
    return out.map((c) => c.trim());
  };
  const columns = splitLine(lines[0]);
  const rows: (string | number | null)[][] = lines.slice(1).map((line) => {
    const cells = splitLine(line);
    return columns.map((_, i) => {
      const raw = cells[i] ?? "";
      if (raw === "" || raw.toLowerCase() === "na" || raw.toLowerCase() === "nan") {
        return null;
      }
      const num = Number(raw);
      return Number.isFinite(num) ? num : raw;
    });
  });
  const numeric: Record<string, boolean> = {};
  columns.forEach((col, ci) => {
    let seen = 0;
    let allNum = true;
    for (const row of rows) {
      const v = row[ci];
      if (v === null) continue;
      seen++;
      if (typeof v !== "number") allNum = false;
    }
    numeric[col] = seen > 0 && allNum;
  });
  return { columns, rows, numeric };
}

// ---------------------------------------------------------------------------
// Statistics core (no external deps; accurate enough for the demo)
// ---------------------------------------------------------------------------

export function mean(xs: number[]): number {
  return xs.reduce((a, b) => a + b, 0) / xs.length;
}

/** Sample variance (n - 1), matching numpy's ddof=1 default. */
export function variance(xs: number[]): number {
  if (xs.length < 2) return 0;
  const m = mean(xs);
  return xs.reduce((acc, x) => acc + (x - m) * (x - m), 0) / (xs.length - 1);
}

export function sd(xs: number[]): number {
  return Math.sqrt(variance(xs));
}

/** numpy-default linear-interpolation quantile on a sorted array. */
export function quantileSorted(sorted: number[], q: number): number {
  const n = sorted.length;
  if (n === 0) return NaN;
  if (n === 1) return sorted[0];
  const pos = (n - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  if (lo === hi) return sorted[lo];
  return sorted[lo] + (pos - lo) * (sorted[hi] - sorted[lo]);
}

export function median(xs: number[]): number {
  return quantileSorted([...xs].sort((a, b) => a - b), 0.5);
}

/** Average ranks with tie correction. */
export function ranks(xs: number[]): number[] {
  const order = xs.map((v, i) => [v, i] as const).sort((a, b) => a[0] - b[0]);
  const out = new Array<number>(xs.length);
  let i = 0;
  while (i < order.length) {
    let j = i;
    while (j + 1 < order.length && order[j + 1][0] === order[i][0]) j++;
    const avg = (i + j) / 2 + 1;
    for (let k = i; k <= j; k++) out[order[k][1]] = avg;
    i = j + 1;
  }
  return out;
}

/** Small seeded PRNG (reproducible across runs and machines). */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gammaln(x: number): number {
  const g = [
    76.18009172947146, -86.50532032941677, 24.01409824083091,
    -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5,
  ];
  let y = x;
  let tmp = x + 5.5;
  tmp -= (x + 0.5) * Math.log(tmp);
  let ser = 1.000000000190015;
  for (let j = 0; j < 6; j++) ser += g[j] / ++y;
  return -tmp + Math.log((2.5066282746310005 * ser) / x);
}

/** Continued fraction for the incomplete beta (Lentz, Numerical Recipes). */
function betacf(a: number, b: number, x: number): number {
  const MAXIT = 300;
  const EPS = 3e-14;
  const FPMIN = 1e-300;
  const qab = a + b;
  const qap = a + 1;
  const qam = a - 1;
  let c = 1;
  let d = 1 - (qab * x) / qap;
  if (Math.abs(d) < FPMIN) d = FPMIN;
  d = 1 / d;
  let h = d;
  for (let m = 1; m <= MAXIT; m++) {
    const m2 = 2 * m;
    let aa = (m * (b - m) * x) / ((qam + m2) * (a + m2));
    d = 1 + aa * d;
    if (Math.abs(d) < FPMIN) d = FPMIN;
    c = 1 + aa / c;
    if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    h *= d * c;
    aa = (-(a + m) * (qab + m) * x) / ((a + m2) * (qap + m2));
    d = 1 + aa * d;
    if (Math.abs(d) < FPMIN) d = FPMIN;
    c = 1 + aa / c;
    if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1) < EPS) break;
  }
  return h;
}

/** Regularized incomplete beta I_x(a, b). */
export function betai(a: number, b: number, x: number): number {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  const bt = Math.exp(
    gammaln(a + b) - gammaln(a) - gammaln(b) +
      a * Math.log(x) + b * Math.log(1 - x)
  );
  if (x < (a + 1) / (a + b + 2)) return (bt * betacf(a, b, x)) / a;
  return 1 - (bt * betacf(b, a, 1 - x)) / b;
}

/** Two-sided p-value for Student's t. */
export function tTwoSidedP(t: number, df: number): number {
  if (!Number.isFinite(t) || df <= 0) return NaN;
  return betai(df / 2, 0.5, df / (df + t * t));
}

/** Critical value t* with two-sided tail probability 1 - conf. */
export function tCrit(conf: number, df: number): number {
  const target = 1 - conf;
  if (target <= 0) return Infinity;
  let hi = 1;
  let guard = 0;
  while (tTwoSidedP(hi, df) > target && guard < 60) {
    hi *= 2;
    guard++;
  }
  let lo = 0;
  for (let i = 0; i < 80; i++) {
    const mid = (lo + hi) / 2;
    if (tTwoSidedP(mid, df) > target) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}

/** Abramowitz & Stegun 7.1.26 (|error| <= 1.5e-7). */
function erf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const ax = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * ax);
  const y =
    1 -
    ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t -
      0.284496736) *
      t +
      0.254829592) *
      t *
      Math.exp(-ax * ax);
  return sign * y;
}

export function normalCdf(x: number): number {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

/** Inverse normal CDF (Acklam's rational approximation). */
export function normInv(p: number): number {
  if (p <= 0) return -Infinity;
  if (p >= 1) return Infinity;
  const a = [
    -3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2,
    1.38357751867269e2, -3.066479806614716e1, 2.506628277459239,
  ];
  const b = [
    -5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2,
    6.680131188771972e1, -1.328068155288572e1,
  ];
  const c = [
    -7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838,
    -2.549732539343734, 4.374664141464968, 2.938163982698783,
  ];
  const d = [
    7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996,
    3.754408661907416,
  ];
  const pLow = 0.02425;
  let q: number;
  if (p < pLow) {
    q = Math.sqrt(-2 * Math.log(p));
    return (
      (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    );
  }
  if (p > 1 - pLow) {
    q = Math.sqrt(-2 * Math.log(1 - p));
    return (
      -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    );
  }
  q = p - 0.5;
  const r = q * q;
  return (
    ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) *
      q) /
    (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
  );
}

export function pearsonR(xs: number[], ys: number[]): number {
  const n = xs.length;
  if (n < 2) return NaN;
  const mx = mean(xs);
  const my = mean(ys);
  let sxy = 0;
  let sxx = 0;
  let syy = 0;
  for (let i = 0; i < n; i++) {
    const dx = xs[i] - mx;
    const dy = ys[i] - my;
    sxy += dx * dy;
    sxx += dx * dx;
    syy += dy * dy;
  }
  if (sxx === 0 || syy === 0) return NaN;
  return sxy / Math.sqrt(sxx * syy);
}

/** Hedges' g with the small-sample correction, pooled SD. */
export function hedgesG(diff: number, s1: number, s2: number, n1: number, n2: number): number {
  const df = n1 + n2 - 2;
  if (df <= 0) return NaN;
  const sp = Math.sqrt(((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / df);
  if (sp === 0) return NaN;
  const j = 1 - 3 / (4 * df - 1);
  return (diff / sp) * j;
}

export function magnitudeLabel(g: number): string {
  const a = Math.abs(g);
  if (!Number.isFinite(g)) return "—";
  if (a < 0.2) return "negligible";
  if (a < 0.5) return "small";
  if (a < 0.8) return "medium";
  return "large";
}

// ---------------------------------------------------------------------------
// Preprocessing pipeline
// ---------------------------------------------------------------------------

export class SimValidationError extends Error {
  readonly fields: Record<string, string>;
  constructor(fields: Record<string, string>, message?: string) {
    super(message ?? Object.values(fields).join("; "));
    this.name = "SimValidationError";
    this.fields = fields;
  }
}

export class SimUnsupportedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SimUnsupportedError";
  }
}

export interface RoleColumns {
  value?: string;
  group?: string;
  x?: string;
  y?: string;
}

export function rolesFromResult(result: Result): RoleColumns {
  const roles: RoleColumns = {};
  for (const v of result.design.variables) {
    if (v.role === "value" && !roles.value) roles.value = v.name;
    else if (v.role === "group" && !roles.group) roles.group = v.name;
    else if (v.role === "x" && !roles.x) roles.x = v.name;
    else if (v.role === "y" && !roles.y) roles.y = v.name;
  }
  return roles;
}

export interface PrepPlan {
  steps: PreprocessingStep[];
  nInput: number;
  /** Rows surviving filters/outliers/transforms (before complete-case). */
  nUsed: number;
  nDropped: number;
  rows: (string | number | null)[][];
}

function numericColumnValues(
  rows: (string | number | null)[][],
  colIndex: number
): number[] {
  const out: number[] = [];
  for (const row of rows) {
    const v = row[colIndex];
    if (typeof v === "number" && Number.isFinite(v)) out.push(v);
  }
  return out;
}

function validatePreprocessing(
  ds: SimDataset,
  pp: Preprocessing,
  roles: RoleColumns
): void {
  const fields: Record<string, string> = {};
  pp.filters.forEach((f, i) => {
    const ci = ds.columns.indexOf(f.column);
    if (ci < 0) {
      fields[`filters.${i}.column`] = `unknown column "${f.column}"`;
      return;
    }
    const isNum = ds.numeric[f.column];
    if (f.op === "in") {
      const parts = f.value.split(",").map((s) => s.trim()).filter(Boolean);
      if (parts.length === 0) {
        fields[`filters.${i}.value`] = "list at least one value";
      } else if (isNum && parts.some((p) => !Number.isFinite(Number(p)))) {
        fields[`filters.${i}.value`] = `"${f.value}" is not a numeric list for column "${f.column}"`;
      }
    } else if (["<", "<=", ">", ">="].includes(f.op)) {
      if (isNum && !Number.isFinite(Number(f.value))) {
        fields[`filters.${i}.value`] = `"${f.value}" is not a number for column "${f.column}"`;
      } else if (!isNum) {
        fields[`filters.${i}.value`] = `ordering is not supported on text column "${f.column}"`;
      }
    } else if (isNum && !Number.isFinite(Number(f.value))) {
      fields[`filters.${i}.value`] = `"${f.value}" is not a number for column "${f.column}"`;
    }
  });
  if (pp.outliers) {
    const o = pp.outliers;
    if (!(o.threshold > 0)) {
      fields["outliers.threshold"] = "threshold must be greater than 0";
    }
    for (const col of o.columns) {
      const ci = ds.columns.indexOf(col);
      if (ci < 0) fields["outliers.columns"] = `unknown column "${col}"`;
      else if (!ds.numeric[col]) {
        fields["outliers.columns"] = `column "${col}" is not numeric`;
      }
    }
  }
  pp.transforms.forEach((t, i) => {
    const ci = ds.columns.indexOf(t.column);
    if (ci < 0) {
      fields[`transforms.${i}.column`] = `unknown column "${t.column}"`;
    } else if (!ds.numeric[t.column]) {
      fields[`transforms.${i}.column`] = `column "${t.column}" is not numeric`;
    }
  });
  if (pp.resampling) {
    const r = pp.resampling;
    if (!Number.isInteger(r.n_resamples) || r.n_resamples < 100 || r.n_resamples > 100000) {
      fields["resampling.n_resamples"] = "resamples must be an integer between 100 and 100000";
    }
    if (r.seed !== null && (!Number.isInteger(r.seed) || r.seed < 0)) {
      fields["resampling.seed"] = "seed must be a non-negative integer";
    }
    if (r.kind === "permutation" && !roles.group) {
      fields["resampling.kind"] = "permutation needs a two-level group column";
    }
  }
  if (Object.keys(fields).length > 0) {
    throw new SimValidationError(fields);
  }
}

function applyFilter(
  rows: (string | number | null)[][],
  colIndex: number,
  op: string,
  rawValue: string,
  isNum: boolean
): (string | number | null)[][] {
  const numericValue = Number(rawValue);
  const list = rawValue.split(",").map((s) => s.trim()).filter(Boolean);
  return rows.filter((row) => {
    const v = row[colIndex];
    if (v === null) return false;
    if (isNum) {
      const nv = typeof v === "number" ? v : NaN;
      if (!Number.isFinite(nv)) return false;
      switch (op) {
        case "==": return nv === numericValue;
        case "!=": return nv !== numericValue;
        case "<": return nv < numericValue;
        case "<=": return nv <= numericValue;
        case ">": return nv > numericValue;
        case ">=": return nv >= numericValue;
        case "in": return list.some((p) => nv === Number(p));
        default: return false;
      }
    }
    const sv = String(v);
    switch (op) {
      case "==": return sv === rawValue;
      case "!=": return sv !== rawValue;
      case "in": return list.includes(sv);
      default: return false;
    }
  });
}

/**
 * Run filters → outliers → transforms over the dataset and report row counts
 * per step. Pure counting plus value transforms; no statistics are produced
 * here. Throws SimValidationError with per-control field paths (the sim's
 * equivalent of the backend's 422).
 */
export function planPreprocessing(
  ds: SimDataset,
  pp: Preprocessing,
  roles: RoleColumns
): PrepPlan {
  validatePreprocessing(ds, pp, roles);
  const steps: PreprocessingStep[] = [];
  let rows = ds.rows;
  const nInput = rows.length;

  for (let i = 0; i < pp.filters.length; i++) {
    const f = pp.filters[i];
    const ci = ds.columns.indexOf(f.column);
    const before = rows.length;
    rows = applyFilter(rows, ci, f.op, f.value, Boolean(ds.numeric[f.column]));
    steps.push({
      step: `filter ${f.column} ${f.op} ${f.value}`,
      n_before: before,
      n_after: rows.length,
    });
  }

  if (pp.outliers) {
    const o = pp.outliers;
    const cols = o.columns.length
      ? o.columns
      : ds.columns.filter((c) => ds.numeric[c]);
    for (const col of cols) {
      const ci = ds.columns.indexOf(col);
      const values = numericColumnValues(rows, ci);
      if (values.length < 4) continue;
      let drop: (v: number) => boolean;
      if (o.method === "iqr") {
        const sorted = [...values].sort((a, b) => a - b);
        const q1 = quantileSorted(sorted, 0.25);
        const q3 = quantileSorted(sorted, 0.75);
        const iqr = q3 - q1;
        if (iqr === 0) continue;
        const lo = q1 - o.threshold * iqr;
        const hi = q3 + o.threshold * iqr;
        drop = (v) => v < lo || v > hi;
      } else if (o.method === "zscore") {
        const m = mean(values);
        const s = sd(values);
        if (s === 0) continue;
        drop = (v) => Math.abs(v - m) / s > o.threshold;
      } else {
        const med = median(values);
        const mad = median(values.map((v) => Math.abs(v - med)));
        if (mad === 0) continue;
        drop = (v) => Math.abs(v - med) / (1.4826 * mad) > o.threshold;
      }
      const before = rows.length;
      rows = rows.filter((row) => {
        const v = row[ci];
        if (typeof v !== "number" || !Number.isFinite(v)) return true;
        return !drop(v);
      });
      steps.push({
        step: `outliers ${o.method} ${col} (k=${o.threshold})`,
        n_before: before,
        n_after: rows.length,
      });
    }
  }

  for (let i = 0; i < pp.transforms.length; i++) {
    const t = pp.transforms[i];
    const ci = ds.columns.indexOf(t.column);
    const values = numericColumnValues(rows, ci);
    if (values.length === 0) {
      throw new SimValidationError(
        { [`transforms.${i}.column`]: `no numeric values left in "${t.column}"` },
        `no numeric values left in "${t.column}"`
      );
    }
    if (t.fn === "log" && values.some((v) => v <= 0)) {
      throw new SimValidationError(
        { [`transforms.${i}`]: `log needs positive values in "${t.column}"` },
        `log needs positive values in "${t.column}"`
      );
    }
    if (t.fn === "log1p" && values.some((v) => v <= -1)) {
      throw new SimValidationError(
        { [`transforms.${i}`]: `log1p needs values > -1 in "${t.column}"` },
        `log1p needs values > -1 in "${t.column}"`
      );
    }
    if (t.fn === "sqrt" && values.some((v) => v < 0)) {
      throw new SimValidationError(
        { [`transforms.${i}`]: `sqrt needs non-negative values in "${t.column}"` },
        `sqrt needs non-negative values in "${t.column}"`
      );
    }
    if (t.fn === "standardize") {
      const s = sd(values);
      if (s === 0) {
        throw new SimValidationError(
          { [`transforms.${i}`]: `cannot standardize constant column "${t.column}"` },
          `cannot standardize constant column "${t.column}"`
        );
      }
      const m = mean(values);
      rows = rows.map((row) => {
        const v = row[ci];
        if (typeof v !== "number" || !Number.isFinite(v)) return row;
        const next = [...row];
        next[ci] = (v - m) / s;
        return next;
      });
    } else {
      const fn =
        t.fn === "log" ? Math.log : t.fn === "log1p" ? Math.log1p : Math.sqrt;
      rows = rows.map((row) => {
        const v = row[ci];
        if (typeof v !== "number" || !Number.isFinite(v)) return row;
        const next = [...row];
        next[ci] = fn(v);
        return next;
      });
    }
    steps.push({
      step: `transform ${t.column} → ${t.fn}`,
      n_before: rows.length,
      n_after: rows.length,
    });
  }

  return {
    steps,
    nInput,
    nUsed: rows.length,
    nDropped: nInput - rows.length,
    rows,
  };
}

// ---------------------------------------------------------------------------
// Rerun simulation
// ---------------------------------------------------------------------------

let simCounter = 0;

function nextSimId(): string {
  simCounter += 1;
  return `r_sim_${simCounter.toString(16).padStart(4, "0")}${Math.random()
    .toString(16)
    .slice(2, 6)}`;
}

function completeCases(
  ds: SimDataset,
  rows: (string | number | null)[][],
  roleCols: number[]
): (string | number | null)[][] {
  return rows.filter((row) =>
    roleCols.every((ci) => {
      const v = row[ci];
      if (v === null) return false;
      // Numeric roles must be finite numbers; categorical roles just need a value.
      if (ds.numeric[ds.columns[ci]]) {
        return typeof v === "number" && Number.isFinite(v);
      }
      return true;
    })
  );
}

function buildParams(
  parent: Result,
  changes: Record<string, Scalar>
): Record<string, Param> {
  const out: Record<string, Param> = { ...parent.params };
  for (const [key, value] of Object.entries(changes)) {
    const existing = out[key];
    out[key] = existing
      ? { ...existing, value }
      : { value, type: typeof value === "number" ? "number" : "string", editable: true };
  }
  return out;
}

function effectiveNumber(
  params: Record<string, Scalar>,
  parent: Result,
  key: string,
  fallback: number
): number {
  const raw = params[key] ?? parent.params[key]?.value;
  const n = Number(raw);
  return Number.isFinite(n) ? n : fallback;
}

interface ComputeContext {
  parent: Result;
  params: Record<string, Scalar>;
  pp: Preprocessing;
  ds: SimDataset;
  plan: PrepPlan;
  steps: PreprocessingStep[];
  usedRows: (string | number | null)[][];
  childId: string;
  conf: number;
  resampling: Preprocessing["resampling"];
  rng: () => number;
  unit: string | null;
}

function baseChildFields(ctx: ComputeContext) {
  const { parent, plan, steps, usedRows } = ctx;
  const di: DataIssues = {
    missing_by_column: parent.data_issues?.missing_by_column ?? {},
    n_input: plan.nInput,
    n_used: usedRows.length,
    n_dropped: plan.nInput - usedRows.length,
    policy: isPreprocessingActive(ctx.pp)
      ? describePreprocessing(ctx.pp).join(" → ")
      : parent.data_issues?.policy ?? "Complete cases on selected columns",
    warnings: [],
    steps,
  };
  if (di.n_dropped > 0) {
    di.warnings.push(
      `Preprocessing dropped ${di.n_dropped} of ${di.n_input} rows.`
    );
  }
  const status: Result["status"] =
    di.warnings.length > 0 && usedRows.length > 0 ? "warning" : "success";
  return { di, status };
}

function simProvenance(ctx: ComputeContext, executionParams: Record<string, unknown>) {
  const { parent, pp } = ctx;
  return {
    dataset_hash: parent.provenance.dataset_hash ?? null,
    code: "frontend.sim@1",
    lib_versions: parent.provenance.lib_versions,
    timestamp: new Date().toISOString(),
    preprocessing: isPreprocessingActive(pp)
      ? describePreprocessing(pp)
      : ["Complete cases on selected columns"],
    execution_params: {
      ...executionParams,
      ...(isPreprocessingActive(pp) ? { preprocessing: pp } : {}),
    },
    seed: pp.resampling?.seed ?? parent.provenance.seed ?? null,
    method_version: "1",
  };
}

function blockedResult(ctx: ComputeContext, error: string): Result {
  const { parent, childId } = ctx;
  return {
    id: childId,
    parent_id: parent.id,
    session_id: parent.session_id,
    question: parent.question,
    method: parent.method,
    status: "blocked",
    error,
    design: parent.design,
    params: buildParams(parent, ctx.params),
    stats: [],
    effect: null,
    test: null,
    assumptions: parent.assumptions,
    alternatives: parent.alternatives,
    diagnostics: [],
    data_issues: {
      missing_by_column: parent.data_issues?.missing_by_column ?? {},
      n_input: ctx.plan.nInput,
      n_used: 0,
      n_dropped: ctx.plan.nInput,
      policy: ctx.plan.steps.map((s) => s.step).join(" → ") || "—",
      warnings: [error],
      steps: ctx.plan.steps,
    },
    data: parent.data,
    views: parent.views,
    provenance: simProvenance(ctx, ctx.params as Record<string, unknown>),
  };
}

function makeTest(
  ctx: ComputeContext,
  statistic: number,
  df: number | null,
  p: number,
  nullHypothesis: string
): TestBlock {
  const exploratory = ctx.pp.resampling !== null;
  return {
    statistic,
    df,
    p,
    alternative: "two-sided",
    null_hypothesis: nullHypothesis,
    hypothesis_id: `${exploratory ? "x" : "h"}_sim_${ctx.childId.slice(6)}`,
    family_id: ctx.parent.session_id,
  };
}

function resamplingStats(ctx: ComputeContext): Stat[] {
  const r = ctx.pp.resampling;
  if (!r) return [];
  return [
    { name: "n_resamples", value: r.n_resamples, unit: null, note: r.kind },
  ];
}

function computeGroupComparison(ctx: ComputeContext, welch: boolean): Result {
  const { parent, ds, usedRows, conf, rng } = ctx;
  const roles = rolesFromResult(parent);
  const groupCol = roles.group;
  const valueCol = roles.value;
  if (!groupCol || !valueCol) {
    throw new SimUnsupportedError(
      "sim needs value and group columns for group comparisons"
    );
  }
  const gi = ds.columns.indexOf(groupCol);
  const vi = ds.columns.indexOf(valueCol);
  const labelA = String(
    ctx.params.group_a ??
      parent.params.group_a?.value ??
      parent.design.groups?.[0]?.label ??
      ""
  );
  const labelB = String(
    ctx.params.group_b ??
      parent.params.group_b?.value ??
      parent.design.groups?.[1]?.label ??
      ""
  );

  const units: (string | number)[] = [];
  for (const row of usedRows) {
    const g = row[gi];
    if (g === null) continue;
    if (!units.includes(g)) units.push(g);
  }
  const a = labelA || String(units[0] ?? "");
  const b = labelB || String(units[1] ?? "");
  const valuesA: number[] = [];
  const valuesB: number[] = [];
  for (const row of usedRows) {
    const g = String(row[gi]);
    const v = row[vi];
    if (typeof v !== "number" || !Number.isFinite(v)) continue;
    if (g === a) valuesA.push(v);
    else if (g === b) valuesB.push(v);
  }
  if (valuesA.length < 2 || valuesB.length < 2) {
    return blockedResult(
      ctx,
      `Need at least 2 observations per group after preprocessing (got ${valuesA.length} and ${valuesB.length}).`
    );
  }

  const mA = mean(valuesA);
  const mB = mean(valuesB);
  const vA = variance(valuesA);
  const vB = variance(valuesB);
  const diff = mA - mB;
  const nA = valuesA.length;
  const nB = valuesB.length;

  let t: number;
  let df: number;
  let se: number;
  if (welch) {
    se = Math.sqrt(vA / nA + vB / nB);
    if (se === 0) {
      return blockedResult(ctx, "Zero variance in both groups — cannot test.");
    }
    t = diff / se;
    df =
      (vA / nA + vB / nB) ** 2 /
      ((vA / nA) ** 2 / (nA - 1) + (vB / nB) ** 2 / (nB - 1));
  } else {
    const sp = Math.sqrt(((nA - 1) * vA + (nB - 1) * vB) / (nA + nB - 2));
    se = sp * Math.sqrt(1 / nA + 1 / nB);
    if (se === 0) {
      return blockedResult(ctx, "Zero variance in both groups — cannot test.");
    }
    t = diff / se;
    df = nA + nB - 2;
  }
  const p = tTwoSidedP(t, df);
  const tcrit = tCrit(conf, df);
  const ci = {
    lower: diff - tcrit * se,
    upper: diff + tcrit * se,
    level: conf,
    method: welch ? "Welch-Satterthwaite" : "Pooled (Student)",
  };
  const g = hedgesG(diff, Math.sqrt(vA), Math.sqrt(vB), nA, nB);

  const stats: Stat[] = [
    {
      name: "mean_difference",
      value: diff,
      unit: ctx.unit,
      note: `${a} minus ${b}`,
      ci,
    },
    { name: "mean_a", value: mA, unit: ctx.unit },
    { name: "mean_b", value: mB, unit: ctx.unit },
  ];

  // Resampling: bootstrap percentile CI / permutation null p. Exploratory by
  // contract — flagged via stat notes so integrity never counts it.
  const r = ctx.pp.resampling;
  let testP = p;
  if (r?.kind === "bootstrap") {
    const boots: number[] = [];
    for (let i = 0; i < r.n_resamples; i++) {
      let sa = 0;
      let sb = 0;
      for (let k = 0; k < nA; k++) sa += valuesA[Math.floor(rng() * nA)];
      for (let k = 0; k < nB; k++) sb += valuesB[Math.floor(rng() * nB)];
      boots.push(sa / nA - sb / nB);
    }
    boots.sort((x, y) => x - y);
    const lo = quantileSorted(boots, 0.025);
    const hi = quantileSorted(boots, 0.975);
    stats[0] = {
      ...stats[0],
      ci: { lower: lo, upper: hi, level: conf, method: "percentile bootstrap" },
    };
    const below = boots.filter((d) => d <= 0).length / boots.length;
    const above = boots.filter((d) => d >= 0).length / boots.length;
    testP = Math.min(1, 2 * Math.min(below, above));
    stats.push({ name: "bootstrap_p", value: testP, note: "bootstrap" });
    stats.push(...resamplingStats(ctx));
  } else if (r?.kind === "permutation") {
    const pooled = [...valuesA, ...valuesB];
    let count = 0;
    for (let i = 0; i < r.n_resamples; i++) {
      // Fisher-Yates shuffle of the pooled values, split at nA.
      for (let k = pooled.length - 1; k > 0; k--) {
        const j = Math.floor(rng() * (k + 1));
        [pooled[k], pooled[j]] = [pooled[j], pooled[k]];
      }
      let sa = 0;
      let sb = 0;
      for (let k = 0; k < nA; k++) sa += pooled[k];
      for (let k = nA; k < pooled.length; k++) sb += pooled[k];
      if (Math.abs(sa / nA - sb / nB) >= Math.abs(diff)) count++;
    }
    testP = (1 + count) / (r.n_resamples + 1);
    stats.push({ name: "permutation_p", value: testP, note: "permutation" });
    stats.push(...resamplingStats(ctx));
  }

  const { di, status } = baseChildFields(ctx);
  return {
    id: ctx.childId,
    parent_id: parent.id,
    session_id: parent.session_id,
    question: parent.question,
    method: parent.method,
    status,
    design: parent.design,
    params: buildParams(parent, ctx.params),
    stats,
    effect: Number.isFinite(g)
      ? {
          name: welch ? "Hedges g (pooled SD)" : "Hedges g (pooled SD)",
          value: g,
          ci: null,
          magnitude: magnitudeLabel(g),
        }
      : null,
    test: makeTest(ctx, t, df, testP, "Equal population means"),
    assumptions: parent.assumptions,
    alternatives: parent.alternatives,
    diagnostics: [],
    data_issues: di,
    data: {
      observations: {
        kind: "groups",
        schema: { label: "string", values: "array" },
        values_or_artifact_ref: [
          { label: a, values: valuesA },
          { label: b, values: valuesB },
        ],
      },
    },
    views: parent.views,
    provenance: simProvenance(ctx, {
      confidence_level: conf,
      group_a: a,
      group_b: b,
    } as Record<string, unknown>),
  };
}

function computeCorrelation(ctx: ComputeContext, spearman: boolean): Result {
  const { parent, ds, usedRows, conf, rng } = ctx;
  const roles = rolesFromResult(parent);
  if (!roles.x || !roles.y) {
    throw new SimUnsupportedError("sim needs x and y columns for correlation");
  }
  const xi = ds.columns.indexOf(roles.x);
  const yi = ds.columns.indexOf(roles.y);
  let xs: number[] = [];
  let ys: number[] = [];
  for (const row of usedRows) {
    const xv = row[xi];
    const yv = row[yi];
    if (typeof xv === "number" && typeof yv === "number") {
      xs.push(xv);
      ys.push(yv);
    }
  }
  const n = xs.length;
  if (n < 3) {
    return blockedResult(ctx, `Need at least 3 complete pairs (got ${n}).`);
  }
  if (spearman) {
    const rx = ranks(xs);
    const ry = ranks(ys);
    xs = rx;
    ys = ry;
  }
  const r = pearsonR(xs, ys);
  if (!Number.isFinite(r)) {
    return blockedResult(ctx, "Zero variance in x or y — correlation undefined.");
  }
  const t = r * Math.sqrt((n - 2) / (1 - r * r));
  const df = n - 2;
  const p = tTwoSidedP(t, df);
  let ci: Result["stats"][number]["ci"] = null;
  if (n > 3 && Math.abs(r) < 1) {
    const z = Math.atanh(r);
    const zc = normInv(1 - (1 - conf) / 2);
    const sez = 1 / Math.sqrt(n - 3);
    ci = {
      lower: Math.tanh(z - zc * sez),
      upper: Math.tanh(z + zc * sez),
      level: conf,
      method: "Fisher z",
    };
  }
  const stats: Stat[] = [
    {
      name: "r",
      value: r,
      ci,
      note: spearman ? "Spearman rho (rank)" : "Pearson r",
    },
    { name: "n_pairs", value: n },
  ];
  const rKind = ctx.pp.resampling;
  let testP = p;
  if (rKind?.kind === "bootstrap") {
    const boots: number[] = [];
    for (let i = 0; i < rKind.n_resamples; i++) {
      const bx: number[] = [];
      const by: number[] = [];
      for (let k = 0; k < n; k++) {
        const j = Math.floor(rng() * n);
        bx.push(xs[j]);
        by.push(ys[j]);
      }
      const br = pearsonR(bx, by);
      if (Number.isFinite(br)) boots.push(br);
    }
    if (boots.length > 10) {
      boots.sort((x, y) => x - y);
      stats[0] = {
        ...stats[0],
        ci: {
          lower: quantileSorted(boots, 0.025),
          upper: quantileSorted(boots, 0.975),
          level: conf,
          method: "percentile bootstrap",
        },
      };
      const below = boots.filter((d) => d <= 0).length / boots.length;
      const above = boots.filter((d) => d >= 0).length / boots.length;
      testP = Math.min(1, 2 * Math.min(below, above));
    }
    stats.push({ name: "bootstrap_p", value: testP, note: "bootstrap" });
    stats.push(...resamplingStats(ctx));
  } else if (rKind?.kind === "permutation") {
    let count = 0;
    const shuffledY = [...ys];
    for (let i = 0; i < rKind.n_resamples; i++) {
      for (let k = shuffledY.length - 1; k > 0; k--) {
        const j = Math.floor(rng() * (k + 1));
        [shuffledY[k], shuffledY[j]] = [shuffledY[j], shuffledY[k]];
      }
      const br = pearsonR(xs, shuffledY);
      if (Number.isFinite(br) && Math.abs(br) >= Math.abs(r)) count++;
    }
    testP = (1 + count) / (rKind.n_resamples + 1);
    stats.push({ name: "permutation_p", value: testP, note: "permutation" });
    stats.push(...resamplingStats(ctx));
  }

  const { di, status } = baseChildFields(ctx);
  return {
    id: ctx.childId,
    parent_id: parent.id,
    session_id: parent.session_id,
    question: parent.question,
    method: parent.method,
    status,
    design: parent.design,
    params: buildParams(parent, ctx.params),
    stats,
    effect: {
      name: spearman ? "Spearman rho" : "Pearson r",
      value: r,
      ci: null,
      magnitude: null,
    },
    test: makeTest(
      ctx,
      t,
      df,
      testP,
      spearman ? "No rank association" : "No linear association"
    ),
    assumptions: parent.assumptions,
    alternatives: parent.alternatives,
    diagnostics: [],
    data_issues: di,
    data: {
      observations: {
        kind: "points",
        schema: { x: "number", y: "number" },
        values_or_artifact_ref: usedRows
          .map((row) => ({ x: row[xi], y: row[yi] }))
          .filter(
            (pt): pt is { x: number; y: number } =>
              typeof pt.x === "number" && typeof pt.y === "number"
          ),
      },
    },
    views: parent.views,
    provenance: simProvenance(ctx, {
      confidence_level: conf,
    } as Record<string, unknown>),
  };
}

function computeDescribe(ctx: ComputeContext): Result {
  const { parent, ds, usedRows, conf, rng } = ctx;
  const roles = rolesFromResult(parent);
  if (!roles.value) {
    throw new SimUnsupportedError("sim needs a value column for describe");
  }
  const vi = ds.columns.indexOf(roles.value);
  const values: number[] = [];
  for (const row of usedRows) {
    const v = row[vi];
    if (typeof v === "number" && Number.isFinite(v)) values.push(v);
  }
  if (values.length === 0) {
    return blockedResult(ctx, "No numeric values left after preprocessing.");
  }
  const sorted = [...values].sort((a, b) => a - b);
  const stats: Stat[] = [
    { name: "n", value: values.length },
    { name: "mean", value: mean(values), unit: ctx.unit },
    { name: "sd", value: sd(values), unit: ctx.unit },
    { name: "median", value: median(values), unit: ctx.unit },
    { name: "q1", value: quantileSorted(sorted, 0.25), unit: ctx.unit },
    { name: "q3", value: quantileSorted(sorted, 0.75), unit: ctx.unit },
    { name: "min", value: sorted[0], unit: ctx.unit },
    { name: "max", value: sorted[sorted.length - 1], unit: ctx.unit },
  ];
  const r = ctx.pp.resampling;
  if (r?.kind === "bootstrap") {
    const boots: number[] = [];
    const n = values.length;
    for (let i = 0; i < r.n_resamples; i++) {
      let s = 0;
      for (let k = 0; k < n; k++) s += values[Math.floor(rng() * n)];
      boots.push(s / n);
    }
    boots.sort((a, b) => a - b);
    stats.push({
      name: "mean_ci",
      value: null,
      note: "bootstrap",
      ci: {
        lower: quantileSorted(boots, 0.025),
        upper: quantileSorted(boots, 0.975),
        level: conf,
        method: "percentile bootstrap",
      },
    });
    stats.push(...resamplingStats(ctx));
  }
  const { di, status } = baseChildFields(ctx);
  return {
    id: ctx.childId,
    parent_id: parent.id,
    session_id: parent.session_id,
    question: parent.question,
    method: parent.method,
    status,
    design: parent.design,
    params: buildParams(parent, ctx.params),
    stats,
    effect: null,
    test: null,
    assumptions: parent.assumptions,
    alternatives: parent.alternatives,
    diagnostics: [],
    data_issues: di,
    data: {
      observations: {
        kind: "values",
        schema: { value: "number" },
        values_or_artifact_ref: values.map((v) => ({ value: v })),
      },
    },
    views: parent.views,
    provenance: simProvenance(ctx, {
      confidence_level: conf,
    } as Record<string, unknown>),
  };
}

/**
 * Simulate POST /runs/{id}/rerun with preprocessing while the backend
 * contract is absent. Deterministic: same parent + params + pp + seed ⇒ same
 * numbers. Throws SimValidationError (→ inline 422-style reasons) or
 * SimUnsupportedError (→ plain notice) on bad input.
 */
export function simulateRerun(opts: {
  parent: Result;
  params: Record<string, Scalar>;
  pp: Preprocessing;
  ds: SimDataset;
}): Result {
  const { parent, params, pp, ds } = opts;
  const roles = rolesFromResult(parent);
  const plan = planPreprocessing(ds, pp, roles);

  const roleCols: number[] = [];
  for (const col of [roles.value, roles.group, roles.x, roles.y]) {
    if (col) {
      const ci = ds.columns.indexOf(col);
      if (ci >= 0 && !roleCols.includes(ci)) roleCols.push(ci);
    }
  }
  const usedRows = completeCases(ds, plan.rows, roleCols);
  const steps = [
    ...plan.steps,
    {
      step: `complete cases (${roleCols
        .map((ci) => ds.columns[ci])
        .join(", ") || "roles"})`,
      n_before: plan.rows.length,
      n_after: usedRows.length,
    },
  ];

  const unitStat = parent.stats.find(
    (s) => typeof s.value === "number" && s.unit
  );
  const ctx: ComputeContext = {
    parent,
    params,
    pp,
    ds,
    plan,
    steps,
    usedRows,
    childId: nextSimId(),
    conf: effectiveNumber(params, parent, "confidence_level", 0.95),
    resampling: pp.resampling,
    rng: mulberry32(pp.resampling?.seed ?? 42),
    unit: unitStat?.unit ?? null,
  };

  switch (parent.method) {
    case "welch_t":
      return computeGroupComparison(ctx, true);
    case "student_t":
      return computeGroupComparison(ctx, false);
    case "pearson":
      return computeCorrelation(ctx, false);
    case "spearman":
      return computeCorrelation(ctx, true);
    case "describe":
      return computeDescribe(ctx);
    default:
      throw new SimUnsupportedError(
        `preprocessing sim does not support method "${parent.method}" yet`
      );
  }
}

// ---------------------------------------------------------------------------
// Sensitivity sweep
// ---------------------------------------------------------------------------

/** Simulate POST /runs/{id}/sweep {param, values} → exploratory points. */
export function simulateSweep(opts: {
  parent: Result;
  param: string;
  values: number[];
  pp: Preprocessing;
  ds: SimDataset;
}): SweepResponse {
  const { parent, param, values, pp, ds } = opts;
  const points: SweepPoint[] = values.map((value) => {
    try {
      let ppForPoint = pp;
      const params: Record<string, Scalar> = {};
      if (param === "outlier_threshold") {
        if (!pp.outliers) {
          throw new SimValidationError(
            { outliers: "enable outliers before sweeping the threshold" },
            "enable outliers before sweeping the threshold"
          );
        }
        ppForPoint = {
          ...pp,
          outliers: { ...pp.outliers, threshold: value },
        };
      } else {
        params[param] = value;
      }
      const child = simulateRerun({ parent, params, pp: ppForPoint, ds });
      const stat =
        child.stats.find((s) => s.name === "mean_difference") ??
        child.stats.find((s) => s.name === "r") ??
        child.stats.find((s) => typeof s.value === "number");
      return {
        value,
        estimate:
          stat && typeof stat.value === "number" ? stat.value : null,
        ci_lower: stat?.ci?.lower ?? null,
        ci_upper: stat?.ci?.upper ?? null,
        p: child.test?.p ?? null,
        n_used: child.data_issues?.n_used ?? 0,
        status: child.status === "blocked" ? "error" : "ok",
        error: child.error ?? undefined,
      };
    } catch (err) {
      return {
        value,
        estimate: null,
        ci_lower: null,
        ci_upper: null,
        p: null,
        n_used: 0,
        status: "error" as const,
        error: err instanceof Error ? err.message : String(err),
      };
    }
  });
  return {
    sweep_id: `sw_${Math.random().toString(16).slice(2, 10)}`,
    param,
    exploratory: true,
    points,
  };
}

// ---------------------------------------------------------------------------
// Integrity merge (sim runs never reach the backend, so the frontend counts
// them: confirmed inferential children join the family, exploratory ones do
// not and only bump exploratory_count).
// ---------------------------------------------------------------------------

export function isSimulatedRun(run: Result): boolean {
  return (run.provenance?.code ?? "").startsWith("frontend.sim");
}

export function isExploratoryRun(run: Result): boolean {
  return run.stats.some(
    (s) => s.note === "bootstrap" || s.note === "permutation"
  );
}

export function mergeSimIntegrity(
  base: IntegritySnapshot,
  simChildren: Result[]
): IntegritySnapshot {
  const confirmed = simChildren.filter(
    (r) => r.test !== null && r.test !== undefined && !isExploratoryRun(r)
  );
  const exploratoryCount = simChildren.filter(isExploratoryRun).length;
  if (confirmed.length === 0 && exploratoryCount === 0) return base;

  const entries: IntegrityTestEntry[] = base.tests.map((t) => ({ ...t }));
  for (const run of confirmed) {
    entries.push({
      hypothesis_id: run.test!.hypothesis_id,
      run_id: run.id,
      label: `${run.method} · …${run.id.slice(-4)} (sim)`,
      p: run.test!.p,
      bonferroni: 0,
      bh: 0,
    });
  }

  const n = entries.length;
  const bonferroni = entries.map((e) => Math.min(1, e.p * n));
  const order = entries
    .map((_, i) => i)
    .sort((a, b) => entries[a].p - entries[b].p);
  const bh = new Array<number>(n);
  let running = 1;
  for (let k = n - 1; k >= 0; k--) {
    const i = order[k];
    running = Math.min(running, (entries[i].p * n) / (k + 1));
    bh[i] = Math.min(1, running);
  }
  entries.forEach((e, i) => {
    e.bonferroni = bonferroni[i];
    e.bh = bh[i];
  });

  return {
    ...base,
    tests: entries,
    family_n: n,
    session_test_count: n,
    correction_revision: Math.max(base.correction_revision, n),
    exploratory_count: (base.exploratory_count ?? 0) + exploratoryCount,
  };
}

export const SIM_METHODS = new Set([
  "welch_t",
  "student_t",
  "pearson",
  "spearman",
  "describe",
]);