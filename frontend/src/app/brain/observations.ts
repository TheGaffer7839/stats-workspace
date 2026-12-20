import type {Explorable} from "./explore";
import type {TableView} from "@/lib/adjustAnswer";

export interface Mark {label: string; value: number; display: string}
export interface Measure {name: string; dimension: string; marks: Mark[]}

export function observations(ex: Explorable): Measure[] {
  const time = ex.mode === "time";
  const marks = ex.series.flatMap(s => s.points.map(p => ({
    label: time ? (ex.series.length === 1 ? p.label : s.thing + " · " + p.label) : s.thing,
    value: p.y,
    display: p.low !== undefined ? [p.low, p.high].join(" – ") + " " + ex.unit : p.y + " " + ex.unit,
  })));
  const dimension = time ? "date" : ex.spreadOf ? "reading" : "thing";
  const name = ex.spreadOf || (time && ex.series.length === 1 ? ex.series[0].thing : "value");
  return [{name: name + (ex.unit ? " (" + ex.unit + ")" : ""), dimension, marks}];
}

// Accept a complete numeric field with an unambiguous row key. Never parse prose, quotes or IDs.
export function tableMeasures(table?: TableView | null): Measure[] {
  if (!table?.columns || !table.rows?.length) return [];
  const {columns, rows} = table;
  if (columns.includes("finding") && columns.includes("figures")) return [];
  const unique = (i: number) => new Set(rows.map(r => String(r[i] ?? "").trim()).filter(Boolean)).size === rows.length;
  const ignored = /^(?:id|quote|url|source|unit|raw_value|low|high|rank)$/i;
  const dates = /^(?:day|year|date|month|season|time|period)$/i;
  const key = columns.findIndex((c,i) => !ignored.test(c) && unique(i) &&
    (dates.test(c) || rows.every(r => typeof r[i] === "string" && !Number.isFinite(Number(r[i])))));
  if (key < 0) return [];
  return columns.flatMap((name,i) => {
    if (i === key || ignored.test(name) || dates.test(name)) return [];
    const marks: Mark[] = [];
    for (const r of rows) {
      const cell = r[i];
      if (cell == null || cell === "") continue;
      if (typeof cell !== "number" && !/^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?%?$/.test(String(cell))) return [];
      const value = Number(String(cell).replace(/[,%]/g,""));
      if (!Number.isFinite(value)) return [];
      marks.push({label: String(r[key]), value, display: String(cell)});
    }
    return marks.length ? [{name, dimension: columns[key], marks}] : [];
  });
}

// The histogram's labels represent bins, not the individual observations in its source table.
export function plotMeasures(chart: import("./QuickChart").ChartData | null | undefined, rows: Measure[]): Measure[] {
  if (!chart) return rows;
  const options = [chart, ...(chart.alternatives ?? [])];
  const result = [...rows];
  for (const plot of options) {
    if (plot.kind === "histogram") {
      const marks = plot.bins.map(b => ({label:b.label, value:b.count, display:String(b.count)}));
      if (new Set(marks.map(m => m.label)).size !== marks.length) continue;
      const counts = {name:"Count", dimension:"interval", marks};
      if (plot === chart) result.unshift(counts);
      else result.push(counts);
    }
    if ((plot.kind === "scatter" || plot.kind === "points") && !result.length &&
        new Set(plot.points.map(p => p.label)).size === plot.points.length) {
      for (const axis of ["y","x"] as const) result.push({
        name: plot[axis], dimension: chart.table?.columns[0] || "point",
        marks: plot.points.map(p => ({label:p.label, value:p[axis], display:String(p[axis])})),
      });
    }
  }
  return result.filter(m => m.marks.length);
}

// A longer chart projection may omit the source table's indicator and unit.
// Relabel only a single measure. Never use a requested unit on its own.
export function analysisTable(sample: TableView, source: TableView | null | undefined,
  requested: string | null | undefined, findings: string[]): TableView {
  const measures = tableMeasures(sample);
  if (measures.length !== 1 || sample.columns.includes("unit")) return sample;
  const {name, marks} = measures[0];
  if (name.includes("[") || name.includes("(")) return sample;
  const shared = source?.columns.includes(name);
  const unique = (key: string) => {
    if (!source || !shared || !source.columns.includes(key)) return "";
    const i = source.columns.indexOf(key);
    const labels = new Set(source.rows.map(row => String(row[i] ?? "").trim()));
    return labels.size === 1 ? [...labels][0] : "";
  };
  let unit = unique("unit");
  const label = name === "value" ? unique("indicator") || name : name;
  if (!unit && shared && !source?.columns.includes("unit") && requested && name !== "value") {
    const normalize = (s: string) => s.toLowerCase().replace(/\s+per\s+|\s*\/\s*/g, "/");
    // Require a finding that actually states a plotted figure with this unit.
    const evidence = findings.map(normalize);
    const target = normalize(requested);
    const figures = new Set(marks.map(m => m.display));
    for (const line of evidence) {
      for (const m of line.matchAll(/(?<![\d.,+-])\d+(?:\.\d+)?\s+([^\s,;.]+)/g)) {
        if (m[1] === target && figures.has(m[0].split(/\s/)[0])) unit = requested;
      }
    }
  }
  if (!unit || /[|\n]/.test(label + unit)) return sample;
  return {...sample, columns: sample.columns.map(c => c === name ? label + " (" + unit + ")" : c)};
}
