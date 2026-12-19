/**
 * Turns the brain's `data` rows (every verified value it used) into chartable series, in the browser only.
 * Nothing here fetches: tweaking the period, comparing two things or fitting a trend all run on what the
 * answer already carries. Only a drill-down into data the answer doesn't have asks the brain again.
 */

export interface DataTable {columns: string[]; rows: (string | number | null)[][]}
export type AnalysisOffer =
  | {kind: "chart"; types: string[]}
  | {kind: "tweak"; what: string; from: number | string; to: number | string}
  | {kind: "analysis"; name: string; label: string}
  | {kind: "drill"; label: string; question: string; fetch?: string}
  | {kind: "head_to_head"; label: string; things: string[]};
export interface Analysis {findings: string[]; offers: AnalysisOffer[]}

export interface Point {x: number; label: string; y: number; low?: number; high?: number; raw: string; source: string; url: string; quote: string}
export interface Series {thing: string; points: Point[]}
export interface Explorable {mode: "time" | "compare"; series: Series[]; unit: string; spreadOf?: string}

const SCALE: Record<string, number> = {thousand: 1e3, million: 1e6, mn: 1e6, billion: 1e9, bn: 1e9, trillion: 1e12, tn: 1e12};
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** "5,895 m (19,341 ft)" -> 5895; "between 17 and 21 million" -> 19e6 (range 17e6–21e6); "US$5.58" -> 5.58. */
export function parseValue(raw: string | number | null, unit = ""): {y: number; low?: number; high?: number} | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === "number") return Number.isFinite(raw) ? {y: raw} : null;
  const text = raw.toLowerCase().replace(/(\d),(?=\d{3}\b)/g, "$1").replace(/\s+/g, " ");
  // "151 feet 1 inch (46 meters)" with unit "meters": take the number written next to the stated unit.
  const u = unitWords(unit);
  if (u) {
    const at = text.match(new RegExp(`(-?\\d+(?:\\.\\d+)?)\\s*(?:${u})\\b`));
    if (at && !/between|range/.test(text)) return {y: Number(at[1])};
  }
  const scaleOf = (s: string) => {const m = s.match(/^\s*(thousand|million|mn|billion|bn|trillion|tn)\b/); return m ? SCALE[m[1]] : 1;};
  const range = text.match(/(-?\d+(?:\.\d+)?)\s*(?:and|to|–|-|—)\s*(-?\d+(?:\.\d+)?)(.*)/);
  if (range && /between|range|from|–|—|\bto\b/.test(text)) {
    const k = scaleOf(range[3]);
    const lo = Number(range[1]) * k, hi = Number(range[2]) * k;
    if (Number.isFinite(lo) && Number.isFinite(hi) && hi > lo) return {y: (lo + hi) / 2, low: lo, high: hi};
  }
  const m = text.match(/(-?\d+(?:\.\d+)?)(.*)/);
  if (!m) return null;
  const y = Number(m[1]) * scaleOf(m[2]);
  return Number.isFinite(y) ? {y} : null;
}

function unitWords(unit: string) {
  const u = unit.trim().toLowerCase();
  if (["m", "metre", "metres", "meter", "meters"].includes(u)) return "m|metres?|meters?";
  if (["km", "kilometre", "kilometres", "kilometer", "kilometers"].includes(u)) return "km|kilometres?|kilometers?";
  if (["ft", "feet", "foot"].includes(u)) return "ft|feet|foot";
  if (["kg", "kilogram", "kilograms"].includes(u)) return "kg|kilograms?";
  if (["mi", "mile", "miles"].includes(u)) return "mi|miles?";
  return "";
}

/** "2007" -> 2007; "September 2026" -> 2026.67; "Q3 2024" -> 2024.5; "2026-09" -> 2026.67. Empty -> null. */
export function parseDate(raw: string | number | null): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const s = String(raw).toLowerCase();
  const year = s.match(/\b(1[89]\d\d|20\d\d)\b/);
  if (!year) return null;
  const y = Number(year[1]);
  const iso = s.match(/\b(1[89]\d\d|20\d\d)-(0[1-9]|1[0-2])\b/);
  if (iso) return y + (Number(iso[2]) - 1) / 12;
  const q = s.match(/\bq([1-4])\b/);
  if (q) return y + (Number(q[1]) - 1) / 4;
  const month = MONTHS.findIndex(mo => new RegExp(`\\b${mo}`).test(s));
  if (month >= 0) return y + month / 12;
  return y;
}

const TIME_KINDS = ["line", "lines", "area", "steps", "multiples"];

/** `chartKind` is the brain's own chart choice: a trend is drawn only when the brain drew one (it only does for a
 *  table read whole or a question about change), so several estimates of one thing show as a spread, never a trend. */
export function explorable(data: DataTable | null | undefined, chartKind?: string | null): Explorable | null {
  if (!data?.rows?.length) return null;
  const col = (name: string) => data.columns.indexOf(name);
  const [ti, di, vi, ui, si, qi, li, lowi, highi, rawi] = ["thing", "date", "value", "unit", "source", "quote", "url", "low", "high", "raw_value"].map(col);
  if (ti < 0 || vi < 0) return null;
  const byThing = new Map<string, Point[]>();
  // A row with no unit takes the answer's unit, so "151 feet 1 inch (46 meters)" next to "324 m" reads 46.
  let unit = ui >= 0 ? String(data.rows.map(r => r[ui]).find(u => u && String(u).trim()) ?? "") : "";
  for (const row of data.rows) {
    const v = parseValue(row[vi], (ui >= 0 && String(row[ui] ?? "").trim()) || unit);
    if (!v) continue;
    // Trust only explicit, numeric backend bounds; never infer bounds from a source quotation.
    const low = row[lowi], high = row[highi];
    if (typeof low === "number" && typeof high === "number" && Number.isFinite(low) &&
        Number.isFinite(high) && low < high && low <= v.y && v.y <= high) {
      v.low = low; v.high = high;
    }
    const thing = String(row[ti] ?? "").trim() || "Value";
    const x = di >= 0 ? parseDate(row[di]) : null;
    unit ||= ui >= 0 ? String(row[ui] ?? "") : "";
    const p: Point = {x: x ?? NaN, label: di >= 0 ? String(row[di] ?? "") : "", y: v.y, low: v.low, high: v.high,
      raw: String(row[rawi] ?? row[vi]), source: si >= 0 ? String(row[si] ?? "") : "", url: li >= 0 ? String(row[li] ?? "") : "",
      quote: qi >= 0 ? String(row[qi] ?? "") : ""};
    byThing.set(thing, [...(byThing.get(thing) ?? []), p]);
  }
  if (!byThing.size) return null;
  const dated = [...byThing.values()].flat().filter(p => Number.isFinite(p.x));
  const distinct = new Set(dated.map(p => p.x)).size;
  if (distinct >= 3 && chartKind && TIME_KINDS.includes(chartKind)) {
    const series = [...byThing].map(([thing, pts]) => {
      const seen = new Set<number>();
      const points = pts.filter(p => Number.isFinite(p.x) && !seen.has(p.x) && seen.add(p.x)).sort((a, b) => a.x - b.x);
      return {thing, points};
    }).filter(s => s.points.length >= 2);
    if (series.length) return {mode: "time", series, unit: cleanUnit(unit)};
  }
  // One thing, several readings from different sources: a spread, one bar per reading.
  if (byThing.size === 1) {
    const [[thing, pts]] = [...byThing];
    if (pts.length < 2) return null;
    const labels = pts.map(p => [p.label, p.source].filter(Boolean).join(" · ") || thing);
    const series = pts.map((p, i) => ({thing: labels.filter(l => l === labels[i]).length > 1 ? `${labels[i]} · reading ${i + 1}` : labels[i], points: [p]}));
    return {mode: "compare", series, unit: cleanUnit(unit), spreadOf: thing};
  }
  // Comparison: one value per thing. Several undated readings of one thing show as a range on its bar, never one
  // silently picked; a dated set uses the latest.
  const series = [...byThing].map(([thing, pts]) => {
    const dated = pts.filter(p => Number.isFinite(p.x));
    if (dated.length) return {thing, points: [dated.reduce((a, b) => (b.x > a.x ? b : a))]};
    const lows = pts.map(p => p.low ?? p.y), highs = pts.map(p => p.high ?? p.y);
    const lo = Math.min(...lows), hi = Math.max(...highs);
    if (pts.length === 1 || lo === hi) return {thing, points: [pts[0]]};
    return {thing, points: [{...pts[0], y: (lo + hi) / 2, low: lo, high: hi, source: "", url: "", quote: "", raw: `${lo}–${hi}`} ]};
  });
  return {mode: "compare", series, unit: cleanUnit(unit)};
}

function cleanUnit(u: string) {
  const s = u.trim();
  return /^percent$/i.test(s) ? "%" : s;
}

export function fmt(y: number, unit = ""): string {
  const abs = Math.abs(y);
  const [v, suffix] = abs >= 1e12 ? [y / 1e12, " tn"] : abs >= 1e9 ? [y / 1e9, " bn"] : abs >= 1e6 ? [y / 1e6, " m"] : [y, ""];
  const digits = Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2;
  const n = v.toLocaleString("en", {maximumFractionDigits: digits}) + suffix;
  if (!unit) return n;
  return unit === "%" ? n + "%" : `${n} ${unit}`;
}

export function xLabel(x: number): string {
  const y = Math.floor(x), frac = x - y;
  if (frac < 1e-6) return String(y);
  const m = Math.round(frac * 12);
  return `${MONTHS[m].replace(/^./, c => c.toUpperCase())} ${y}`;
}

/** Least-squares line through the points, with r². */
export function trend(points: {x: number; y: number}[]) {
  const n = points.length;
  if (n < 3) return null;
  const mx = points.reduce((s, p) => s + p.x, 0) / n, my = points.reduce((s, p) => s + p.y, 0) / n;
  let sxy = 0, sxx = 0, syy = 0;
  for (const p of points) {sxy += (p.x - mx) * (p.y - my); sxx += (p.x - mx) ** 2; syy += (p.y - my) ** 2;}
  if (!sxx) return null;
  const slope = sxy / sxx, b = my - slope * mx;
  return {slope, at: (x: number) => b + slope * x, r2: syy ? (sxy * sxy) / (sxx * syy) : 1};
}
