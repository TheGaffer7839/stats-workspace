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
