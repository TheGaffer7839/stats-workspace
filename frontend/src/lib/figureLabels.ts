/**
 * Labels the numbers already written in an answer's sentences: each one gets its unit, the measure it is a figure of,
 * the named thing it belongs to and, for ratios, the ratio type. Nothing here makes a number up: a label is read from the
 * words around a number, and a number is only ever taken from the text it is checked against. A number that cannot be
 * labelled is left unlabelled, so the page keeps it inside its sentence instead of showing it big.
 */

export interface Figure {
  value: number;
  /** The figure as written, with its currency or unit ("$2.77/gal", "9 g"). */
  text: string;
  /** Unit as read ("g", "%", "$/gal", "kcal/100 g"); "" when none. */
  unit: string;
  /** What it is a figure of ("protein", "life expectancy"); "" when it can't be read. */
  measure: string;
  /** Ratio type ("risk ratio", "hazard ratio", "odds ratio", "rate ratio") when the number is one. */
  ratio: string | null;
  /** For a ratio: its 95% range when the sentence gives one. */
  range: [number, number] | null;
  /** For a ratio: the outcome it is about, when written ("serious adverse events"). */
  outcome: string;
  at: number;
  /** Set when the figure is one side of "X vs Y": 0 for X, 1 for Y. */
  pair?: 0 | 1;
}

const CURRENCY: Record<string, string> = {"$": "$", "€": "€", "£": "£", "¥": "¥", "₹": "₹"};
const UNITS = new Set(("% percent per-cent pp percentage-point percentage-points g mg mcg µg ug kg lb lbs oz kcal cal calories calorie kj " +
  "ml l litre litres liter liters gallon gallons gal km m cm mm mi mile miles mph km/h kmh kph hour hours hr hrs minute minutes min mins " +
  "second seconds sec secs day days week weeks month months year years yr yrs mmhg mmol/l mg/dl bpm °c °f degrees tonne tonnes ton tons " +
  "kwh mwh gwh twh w kw mw gw usd eur gbp dollars dollar euros euro pounds cents cent times x-fold fold iu " +
  "mpg mpge hp bhp horsepower ps nm lb-ft rpm psi ft feet inches yd yards ha acres gb tb mb mbps gbps ghz mah wh px").split(" ").map(u => u.replace(/-/g, " ")));
const SCALE = new Set(["thousand", "million", "billion", "trillion", "bn", "mn"]);
const STOP = new Set(("a an the of in on at for to from by with and or vs versus than per its their his her this that these those is are was were be " +
  "been has have had fewer after before since during until about around roughly nearly almost over under up down more less higher lower each every same both average mean median total " +
  "only just also while whereas but which who where when as into across between among some all any most least compared").split(" "));
const RATIO = [
  {re: /\b(?:hazard ratios?|HRs?|aHRs?)\b/i, type: "hazard ratio"},
  {re: /\b(?:odds ratios?|ORs?|aORs?)\b/, type: "odds ratio"},
  {re: /\b(?:odds ratios?)\b/i, type: "odds ratio"},
  {re: /\b(?:incidence rate ratios?|rate ratios?|IRRs?)\b/i, type: "rate ratio"},
  {re: /\b(?:risk ratios?|relative risks?|RRs?)\b/i, type: "risk ratio"},
];
// A number, maybe with a currency before it. Not part of a word ("CO2", "H1N1") or a year range.
const NUMBER = /(?<![\p{L}\d.,])([$€£¥₹])?\s?([-−]?\d[\d,]*(?:\.\d+)?)(?![\p{L}\d])/gu;

const clean = (s: string) => s.toLowerCase().replace(/[^\p{L}\d\s/-]/gu, " ").replace(/\s+/g, " ").trim();
const singular = (w: string) => (w.length > 3 && /[^s]s$/.test(w) ? w.slice(0, -1) : w).replace(/([^aeiou])re$/, "$1er");
/** A measure or outcome reduced to its words, so "Protein content" and "protein" match. */
export const keyOf = (s: string) => clean(s).split(" ").filter(w => w && !STOP.has(w) && !/^\d/.test(w)).map(singular)
  .filter(w => !["content", "level", "amount", "value", "figure", "intake"].includes(w)).slice(0, 4).join(" ");

function words(s: string) { return s.split(/\s+/).filter(Boolean); }

/** Up to three content words, stopping at a break word: a measure name. */
function phrase(ws: string[], skipLead = false): string {
  const out: string[] = [];
  for (const w of ws) {
    const c = clean(w);
    if (skipLead && !out.length && STOP.has(c)) continue;
    if (!c || /^\d/.test(c) || STOP.has(c)) break;
    if (UNITS.has(c)) break;
    out.push(c);
    if (/[,.;:)(]$/.test(w) || out.length === 3) break;
  }
  return out.join(" ");
}

/** Up to three content words read backwards from just before a number: "a top speed of 155" -> "top speed". */
function backPhrase(ws: string[]): string {
  const out: string[] = [];
  const rev = [...ws].reverse();
  for (const [k, w] of rev.entries()) {
    const c = clean(w);
    if (!c || /^\d/.test(c) || STOP.has(c) || UNITS.has(c) || /[,.;:)(]$/.test(w)) {
      if (c === "per" || clean(rev[k] ?? "") === "per") return "";   // "per dozen was $2.30": a basis, not the measure
      break;
    }
    out.unshift(c);
    if (out.length === 2) break;
  }
  return out.join(" ");
}

const MULTI = /^\s?(cu\.? ?ft|cubic (?:feet|foot|metres|meters)|sq\.? ?(?:ft|m|km|mi)|square (?:feet|metres|meters|miles|kilometres|kilometers)|l\/100 ?km|kwh\/100 ?km|miles per gallon|km per litre|km\/l|percentage points?)\b/i;

function unitAfter(rest: string): {unit: string; len: number} {
  const multi = MULTI.exec(rest);
  if (multi) return {unit: multi[1].toLowerCase().replace(/\./g, "").replace(/^cubic (feet|foot)$/, "cu ft").replace(/^square feet$/, "sq ft"), len: multi[0].length};
  const bare = /^\s?(?:\/|per\s)\s?([\p{L}]+)/u.exec(rest);       // "$2.94/gal", "$3 per gallon"
  if (bare && UNITS.has(bare[1].toLowerCase())) return {unit: "/" + bare[1].toLowerCase(), len: bare[0].length};
  const m = /^\s?(%|percentage points?|per ?cent|[\p{L}°µ/]+(?:\/[\p{L}]+)?)/u.exec(rest);
  if (!m) return {unit: "", len: 0};
  let u = m[1].toLowerCase(), len = m[0].length;
  if (u === "%" || /^per ?cent$/.test(u)) u = "%";
  else if (/^percentage points?$/.test(u)) u = "pp";
  else if (SCALE.has(u)) { const more = unitAfter(rest.slice(len)); return {unit: u + (more.unit ? " " + more.unit : ""), len: len + more.len}; }
  else if (!UNITS.has(u)) return {unit: "", len: 0};
  // "per 100 g", "/gal", "per gallon"
  const per = /^\s?(?:\/|per\s)\s?(\d+\s?)?([\p{L}]+)/u.exec(rest.slice(len));
  if (per && (UNITS.has(per[2].toLowerCase()) || per[1])) { u += "/" + (per[1] ?? "") + per[2].toLowerCase(); len += per[0].length; }
  return {unit: u, len};
}

function ratioBefore(text: string, at: number): string | null {
  const back = text.slice(Math.max(0, at - 48), at);
  for (const r of RATIO) if (r.re.test(back)) return r.type;
  return null;
}

/** Every number in a sentence, labelled as far as the words around it allow. */
export function labelFigures(text: string): Figure[] {
  const out: Figure[] = [];
  const skip = new Set<number>();
  for (const m of text.matchAll(NUMBER)) {
    const at = m.index! + m[0].search(/[$€£¥₹\d−-]/), end = m.index! + m[0].length;
    if (skip.has(at)) continue;
    const value = Number(m[2].replace(/−/, "-").replace(/,/g, ""));
    if (!Number.isFinite(value)) continue;
    const rest = text.slice(end);
    // "per 100 g", "/100 g": a basis, not a figure.
    if (/(?:\bper|\/)\s*$/i.test(text.slice(Math.max(0, at - 6), at))) continue;
    // "95% CI" and "(95%" are the confidence level, not a figure.
    if (/^%\s*(?:CI|confidence)/i.test(rest)) continue;
    const cur = m[1] ? CURRENCY[m[1]] : "";
    const {unit: after, len} = unitAfter(rest);
    let unit = cur ? cur + (after ? " " + after : "") : after;
    if (cur && after.startsWith("/")) unit = cur + after;
    else if (cur && /^\//.test(after) === false && after) unit = cur + " " + after;
    const figText = text.slice(at, end + len).trim();
    const ratio = !cur && !after ? ratioBefore(text, at) : null;
    let range: [number, number] | null = null, outcome = "";
    if (ratio) {
      const ci = /^\s*[,;(]?\s*(?:95\s?%\s*)?(?:CI|confidence interval)?[:,]?\s*([-−]?\d+(?:\.\d+)?)\s*(?:–|-|to)\s*([-−]?\d+(?:\.\d+)?)\)?/i.exec(rest);
      if (ci) {
        range = [Number(ci[1].replace("−", "-")), Number(ci[2].replace("−", "-"))];
        for (const n of rest.slice(0, ci[0].length).matchAll(NUMBER)) skip.add(end + n.index!);
      }
      const back = text.slice(Math.max(0, at - 90), at);
      const f = /\b(?:for|of|on)\s+([\p{L}][\p{L}\s-]{2,60})$/u.exec(back.replace(/\b(?:hazard|odds|risk|rate|incidence rate) ratios?\b.*$|\b(?:RR|HR|OR|aOR|aHR|IRR)s?\b.*$|relative risks?\b.*$/i, "").trim())
        ?? /^[^.;]{0,30}?\b(?:for|of|on)\s+([\p{L}][\p{L}\s-]{2,60})/u.exec(rest.slice(range ? 0 : 0));
      outcome = f ? phrase(words(f[1])) : "";
    }
    // The measure: "9 g of protein", "9 g protein", or "protein of 9 g", "life expectancy: 84".
    let measure = "";
    if (!ratio) {
      const fwd = rest.slice(len);
      const of = /^\s+(?:of\s+)?(?:the\s+)?([\p{L}][\p{L}\s-]{1,60})/u.exec(fwd);
      // "9 g of protein" / "6.3 g protein", else "fuel economy at 57 mpg". A verb form ("reported", "combined") is never a measure.
      // Movement words ("peaked", "a dip", "after rising") describe a figure; they are not what it measures.
      const ok = (m: string) => !!m && !/[^e]ed$/.test(m.split(" ").at(-1)!) &&
        !/\b(?:peak|trough|high|low|rise|fall|drop|dip|climb|jump|surge|spike|reach|hit|record)(?:s|ed|ing)?$/.test(m);
      if (of && (unit && !unit.startsWith("$") || /^\s+of\s/.test(fwd))) measure = phrase(words(of[1]));
      if (!ok(measure)) {
        const back = text.slice(Math.max(0, at - 70), at).replace(/\s+$/, "");
        const b = /([\p{L}][\p{L}\s-]{1,60}?)\s*(?:\bof|\bwas|\bwere|\bis|\bare|\bat|\breached|\baveraged|\bstood at|\brose to|\bfell to|\bincreased to|\bdecreased to|\bdropped to|\bclimbed to|:|=|\()\s*(?:about|around|roughly|nearly|almost|over|under|some|only|just)?\s*$/u.exec(back);
        measure = b ? backPhrase(words(b[1])) : "";
        if (!ok(measure)) measure = "";
      }
      // An energy figure names its own measure.
      if (!measure && /^(?:kcal|cal|calories|calorie|kj)(?:\/|$)/.test(after)) measure = "energy";
      // A plain count names itself: "39 trials", "6,300 employees".
      if (!measure && !unit) {
        const noun = /^\s+([\p{L}]{4,})/u.exec(rest);
        if (noun && !STOP.has(noun[1].toLowerCase()) && /s$/i.test(noun[1])) measure = noun[1].toLowerCase();
      }
    }
    out.push({value, text: figText, unit, measure: ratio ? "" : measure, ratio, range, outcome, at});
  }
  // "116 vs 164 kcal", "9 vs 8.9 g protein": the first number takes the second's unit and measure.
  for (let i = 0; i + 1 < out.length; i++) {
    const a = out[i], b = out[i + 1];
    const between = text.slice(a.at + a.text.length, b.at);
    // "57 mpg combined versus 49", "116 vs 164 kcal": up to two words may sit before the "versus".
    if (!/^\s*(?:[\p{L}-]+\s+){0,2}(?:vs\.?|versus|v\.|against|compared (?:to|with))\s*$/iu.test(between)) continue;
    if (!a.unit && !a.ratio) { a.unit = b.unit; a.measure = b.measure || a.measure; }
    else if (!b.unit && !b.ratio && a.unit) { b.unit = a.unit; b.measure = a.measure; }
    if (!b.measure && a.measure && a.unit === b.unit) b.measure = a.measure;
    if (a.measure && !b.measure) continue;
    if (a.unit === b.unit) { a.pair = 0; b.pair = 1; a.measure = b.measure; }
  }
  return out;
}

/** True when a figure may be shown on its own: it says what it measures and in what, or is a typed ratio. */
export function isLabelled(f: Figure): boolean {
  if (f.ratio) return true;
  if (!f.measure) return false;
  return !!f.unit || /s$/.test(f.measure);   // a count names its own unit ("39 trials")
}

/** A number from `figures` (a cell such as "2.769, 2.699") is shown only if it is written in the text itself. */
export function inText(value: number, text: string): boolean {
  return labelFigures(text).some(f => Math.abs(f.value - value) < 1e-9);
}

// ------------------------------------------------------------------ matched tables for "A vs B" questions

export interface Matched {
  things: string[];
  rows: {measure: string; unit: string; values: Record<string, number>}[];
}

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const find = (text: string, name: string) => {
  const base = clean(name).replace(/s$/, "");
  if (base.length < 2) return [] as number[];
  return [...text.matchAll(new RegExp(`\\b${esc(base)}(?:e?s)?\\b`, "giu"))].map(m => m.index!);
};
/** Where a thing is named: its full name, else its distinctive words ("Toyota Prius" is "Prius" when no other thing says Prius). */
let ALL: string[] = [];
const mentions = (text: string, thing: string) => {
  const full = find(text, thing);
  if (full.length) return full;
  const others = new Set(ALL.filter(t => t !== thing).flatMap(t => clean(t).split(" ")));
  return [...new Set(clean(thing).split(" ").filter(w => w.length >= 4 && !STOP.has(w) && !others.has(w)).flatMap(w => find(text, w)))].sort((a, b) => a - b);
};

/** The named thing a figure belongs to: the one named in the same clause, else the nearest one before it. */
function ownerOf(text: string, at: number, things: string[]): string | null {
  const start = Math.max(text.lastIndexOf(";", at), text.lastIndexOf(",", at), text.lastIndexOf(" vs", at), text.lastIndexOf(" versus", at),
    text.lastIndexOf(" while", at), text.lastIndexOf(" whereas", at), text.lastIndexOf(" compared", at), text.lastIndexOf(" than", at), -1);
  const ends = [";", ",", " vs", " versus", " while", " whereas", " compared", " than"].map(s => text.indexOf(s, at)).filter(i => i > at);
  const end = ends.length ? Math.min(...ends) : text.length;
  const inClause = things.filter(t => mentions(text, t).some(i => i >= start && i < end));
  if (inClause.length === 1) return inClause[0];
  let best: string | null = null, dist = Infinity;
  for (const t of things) for (const i of mentions(text, t)) {
    const d = i <= at ? at - i : (i - at) * 1.5;
    if (d < dist) { dist = d; best = t; }
  }
  return dist < 160 ? best : null;
}

/** For "X vs Y" figures: the two things in the order the text names them before the pair ("lentils versus chickpeas ... 9 vs 8.9 g"). */
function pairOwner(text: string, at: number, things: string[], side: 0 | 1): string | null {
  const before = text.slice(0, at);
  const order = things.map(t => ({t, i: mentions(before, t)[0] ?? -1})).filter(x => x.i >= 0).sort((a, b) => a.i - b.i);
  if (order.length === 2) return order[side].t;
  // "lentils have fewer calories (116 vs 164 kcal)": the one named thing comes first, the other is the second.
  if (order.length === 1 && things.length === 2) return side === 0 ? order[0].t : things.find(t => t !== order[0].t)!;
  return null;
}

/** One row per measure, one column per thing, every value with its unit and every value read from the texts given. */
export function matchedTable(things: string[], texts: string[]): Matched | null {
  const named = [...new Set(things.map(t => t.trim()).filter(t => t.length > 1))].slice(0, 4);
  if (named.length < 2) return null;
  ALL = named;
  const rows = new Map<string, {measure: string; unit: string; values: Record<string, number>}>();
  // A row is taken only from one sentence that gives the measure for two or more things: figures from different
  // sentences may be on different bases (raw vs cooked, one year vs another), so they are never paired up.
  const sentences = texts.flatMap(t => (t ?? "").split(/(?<=[.!?\]])\s+(?=[A-Z(\[])/));
  for (const text of sentences) {
    if (!text || text.length > 2000) continue;
    const here = new Map<string, {measure: string; unit: string; values: Record<string, number>}>();
    for (const f of labelFigures(text)) {
      if (f.ratio || !f.measure || !f.unit) continue;
      if (!inText(f.value, text)) continue;          // guard: the number must be in the text it came from
      const owner = f.pair !== undefined ? pairOwner(text, f.at, named, f.pair) ?? ownerOf(text, f.at, named) : ownerOf(text, f.at, named);
      if (!owner) continue;
      // The measure must not just be the thing's own name.
      if (named.some(t => keyOf(t) === keyOf(f.measure))) continue;
      const key = keyOf(f.measure) + "|" + f.unit;
      const row = here.get(key) ?? {measure: f.measure, unit: f.unit, values: {}};
      if (!(owner in row.values)) row.values[owner] = f.value;
      here.set(key, row);
    }
    for (const [key, row] of here) if (!rows.has(key) && Object.keys(row.values).length >= 2) rows.set(key, row);
  }
  const full = [...rows.values()].filter(r => Object.keys(r.values).length >= 2);
  const present = named.filter(t => full.filter(r => t in r.values).length >= 2);
  const out = full.filter(r => present.filter(t => t in r.values).length >= 2);
  if (present.length < 2 || out.length < 2) return null;
  return {things: present, rows: out};
}

/** The matched table as Breakpoint's analysis reads it: a measure column, a unit column, a column per thing. */
export function pairedTable(m: Matched) {
  return {columns: ["measure", "unit", ...m.things], rows: m.rows.map(r => [r.measure, r.unit, ...m.things.map(t => r.values[t] ?? null)])};
}

/** Things a question compares: the ones it names, or the sides of "A vs B" / "A or B" / "A compared with B". */
export function thingsOf(question: string, named: string[]): string[] {
  if (named.length >= 2) return named;
  const q = question.replace(/[?:].*$/, "");
  const parts = q.split(/\s+(?:vs\.?|versus|or|compared (?:to|with)|against)\s+/i).map(s => s.replace(/^.*\b(?:between|is|are|do|does|which)\s+/i, "").trim());
  return parts.length >= 2 ? parts.map(p => p.split(/\s+/).slice(-3).join(" ")) : named;
}

/** A chart's headline figure: one value with its own unit, or nothing ("277 g protein; kcal" joins two units). */
export function headlineValue(v: string | null | undefined): string | null {
  const text = String(v ?? "").trim();
  if (!text || /[;|]/.test(text)) return null;
  // "57.0 mpg / hp / cu ft": several units joined into one label.
  const after = text.replace(/^[^\d]*\d[\d,.]*/, "");
  if (/\s\/\s|,|\band\b/.test(after)) return null;
  const units = new Set(labelFigures(text).map(f => f.unit.replace(/\/.*$/, "")).filter(Boolean));
  return units.size > 1 ? null : text;
}
