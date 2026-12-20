"use client";
import {useMemo, useState} from "react";
import {ArrowUpRight, Check, X, Minus, Info, Calculator} from "lucide-react";
import styles from "./findingCards.module.css";

type Cell = unknown;
interface Table {columns: string[]; rows: Cell[][]}
interface Quote {url: string; title: string}
interface Fig {text: string; value: number; unit: string}
interface Card {i: number; finding: string; figs: Fig[]; side: string; source: string; url: string | null}
interface Point {card: Card; fig: Fig; range: [number, number] | null}
const RATIO = /\b(risk|hazard|odds|ratio|RR|HR|OR)\b/i;
const RATIO_UNIT = "ratio";

const SIDE: Record<string, {label: string; Icon: typeof Check}> = {
  for: {label: "Backs it", Icon: Check}, against: {label: "Goes against", Icon: X},
  mixed: {label: "Mixed", Icon: Minus}, context: {label: "Context", Icon: Info}, computed: {label: "Calculated", Icon: Calculator},
};
const UNIT: Record<string, string> = {"%": "%", percent: "%", "per cent": "%", percentage: "%"};
const NUMBER = /(-?\d[\d,]*(?:\.\d+)?)\s*(%|percent|per cent|[a-zA-Z$€£]+)?/;

function figures(cell: Cell): Fig[] {
  return String(cell ?? "").split(/,\s+/).map(s => s.trim()).filter(Boolean).map(text => {
    const m = NUMBER.exec(text);
    if (!m) return {text, value: NaN, unit: ""};
    const raw = (m[2] ?? "").toLowerCase();
    return {text, value: Number(m[1].replace(/,/g, "")), unit: UNIT[raw] ?? raw};
  });
}
function short(text: string, max = 130) {
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  return cut.slice(0, Math.max(cut.lastIndexOf(" "), max - 20)).replace(/[,;:\s]+$/, "") + "…";
}
const safe = (u: string | null | undefined) => { try { const x = new URL(String(u)); return /^https?:$/.test(x.protocol) ? x.href : null; } catch { return null; } };
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

/** True when an answer's table is the findings table (finding, figures, side, source). */
export function isFindingsTable(t: Table | null | undefined): boolean {
  return !!t && ["finding", "figures", "side", "source"].every(c => t.columns.includes(c));
}

/** Findings as visual cards: the figure big, a bar against comparable figures, the side as a badge, the source as a chip.
 *  Figures that share a unit across sources are shown together as one dot strip. The raw rows stay one tap away. */
export default function FindingCards({table, quotes}: {table: Table; quotes?: Quote[]}) {
  const [open, setOpen] = useState<number | null>(null);
  const [rows, setRows] = useState(false);
  const {cards, groups, unitOf} = useMemo(() => {
    const c = (n: string) => table.columns.indexOf(n);
    const urlOf = new Map((quotes ?? []).map(q => [q.title, safe(q.url)]));
    const cards: Card[] = table.rows.map((r, i) => {
      const source = String(r[c("source")] ?? "");
      return {i, finding: String(r[c("finding")] ?? ""), figs: figures(r[c("figures")]), side: String(r[c("side")] ?? "context"),
        source, url: urlOf.get(source) ?? safe(source)};
    }).filter(k => k.finding);
    // Units that two or more findings report a figure in: those figures can be drawn on one scale.
    // Unit-less figures count as one measure only when they read as ratios (risk, hazard or odds ratios near 1).
    const byUnit = new Map<string, Point[]>();
    for (const card of cards) {
      const fig = card.figs.find(f => Number.isFinite(f.value));
      if (!fig) continue;
      const ratio = !fig.unit && fig.value > 0 && fig.value < 5 && RATIO.test(card.finding);
      const unit = fig.unit || (ratio ? RATIO_UNIT : "");
      if (!unit) continue;
      // Two more figures either side of the main one read as its range (a confidence interval).
      const rest = card.figs.filter(f => f !== fig && Number.isFinite(f.value) && f.unit === fig.unit).map(f => f.value);
      const range = rest.length === 2 && Math.min(...rest) <= fig.value && fig.value <= Math.max(...rest)
        ? [Math.min(...rest), Math.max(...rest)] as [number, number] : null;
      byUnit.set(unit, [...(byUnit.get(unit) ?? []), {card, fig, range}]);
    }
    const groups = [...byUnit.entries()].filter(([u, v]) => v.length >= (u === RATIO_UNIT ? 3 : 2))
      .sort((a, b) => b[1].length - a[1].length).slice(0, 2);
    const unitOf = new Map(groups.flatMap(([u, v]) => v.map(p => [p.card.i, u] as const)));
    return {cards, groups, unitOf};
  }, [table, quotes]);
  const scale = new Map<string, {min: number; max: number}>(groups.map(([u, v]) => {
    const vals = v.flatMap(x => [x.fig.value, ...(x.range ?? [])]);
    if (u !== RATIO_UNIT) return [u, {min: Math.min(0, ...vals), max: Math.max(...vals)}];
    const lo = Math.min(1, ...vals), hi = Math.max(1, ...vals), pad = (hi - lo) * .08 || .05;
    return [u, {min: +(lo - pad).toFixed(2), max: +(hi + pad).toFixed(2)}];
  }));
  const pos = (u: string, v: number) => { const s = scale.get(u)!; return s.max === s.min ? 50 : (v - s.min) / (s.max - s.min) * 100; };
  const sides = cards.reduce<Record<string, number>>((m, k) => (m[k.side] = (m[k.side] ?? 0) + 1, m), {});

  return <div className={styles.wrap} data-testid="finding-cards">
    <div className={styles.tally} aria-label="Findings by side">
      {Object.entries(sides).map(([s, n]) => <span key={s} className={styles.tallySeg} data-side={s} style={{flex: `${n} 1 auto`}}
        title={`${n} ${SIDE[s]?.label ?? s}`}><b>{n}</b> {SIDE[s]?.label ?? s}</span>)}
    </div>
    {groups.map(([unit, v]) => <figure key={unit} className={styles.strip}>
      <figcaption>{unit === RATIO_UNIT ? <>Ratios reported by {v.length} sources <span>· 1 means no difference · lines show each range</span></>
        : <>Figures in <b>{unit}</b> across {v.length} sources</>}</figcaption>
      {unit === RATIO_UNIT ? <div className={styles.rows}>{v.map(({card, fig, range}, i) =>
        <div key={card.i} className={styles.row} data-side={card.side} style={{"--i": i} as React.CSSProperties}
          title={`${fig.text}${range ? ` (${range[0]}–${range[1]})` : ""} · ${card.source}`}>
          <span className={styles.rowLabel}>{card.url ? host(card.url) : short(card.source, 22)}</span>
          <span className={styles.track}>
            <span className={styles.one} style={{left: pos(unit, 1) + "%"}}/>
            {range && <span className={styles.whisker} style={{left: pos(unit, range[0]) + "%", width: pos(unit, range[1]) - pos(unit, range[0]) + "%"}}/>}
            <span className={styles.tick} style={{left: pos(unit, fig.value) + "%"}}/>
          </span>
          <b className={styles.rowValue}>{fig.value}</b>
        </div>)}</div>
      : <div className={styles.axis}>
        {v.map(({card, fig}, i) => <span key={card.i} className={styles.dot} data-side={card.side}
          style={{left: pos(unit, fig.value) + "%", "--i": i} as React.CSSProperties} title={`${fig.text} · ${card.source}`}>
          <i/><small style={{top: i % 2 ? 16 : -22}}>{fig.text.length > 14 ? fig.value.toLocaleString() + (unit === "%" ? "%" : "") : fig.text}</small></span>)}
      </div>}
      <div className={styles.ends} data-rows={unit === RATIO_UNIT || undefined}><span>{scale.get(unit)!.min.toLocaleString()}</span>
        {unit === RATIO_UNIT && <span className={styles.oneLabel} style={{left: pos(unit, 1) + "%"}}>1</span>}<span>{scale.get(unit)!.max.toLocaleString()}</span></div>
    </figure>)}
    <div className={styles.cards}>{cards.map((k, n) => {
      const main = k.figs.find(f => Number.isFinite(f.value)) ?? k.figs[0];
      const S = SIDE[k.side] ?? SIDE.context;
      const full = open === k.i;
      return <article key={k.i} className={styles.card} data-side={k.side} style={{"--i": n} as React.CSSProperties}>
        <header>
          <span className={styles.badge} data-side={k.side}><S.Icon size={12}/>{S.label}</span>
          {k.source && (k.url ? <a className={styles.chip} href={k.url} target="_blank" rel="noreferrer" title={k.source}>{host(k.url) || short(k.source, 28)} <ArrowUpRight size={11}/></a>
            : <span className={styles.chip} title={k.source}>{short(k.source, 28)}</span>)}
        </header>
        {main && <div className={styles.figure}>
          <span className={styles.big}>{main.text.length > 18 ? main.value.toLocaleString() : main.text}</span>
          {k.figs.length > 1 && <span className={styles.more}>{k.figs.filter(f => f !== main).slice(0, 2).map(f => f.text).join(" · ")}</span>}
        </div>}
        {main && unitOf.has(k.i) && <span className={styles.bar} aria-hidden><i style={{width: Math.max(3, pos(unitOf.get(k.i)!, main.value)) + "%"}}/></span>}
        <p className={styles.text}>{full ? k.finding : short(k.finding)}
          {k.finding.length > 130 && <button type="button" className={styles.toggle} onClick={() => setOpen(full ? null : k.i)}>{full ? "Less" : "Read all"}</button>}</p>
      </article>;
    })}</div>
    <button type="button" className={styles.rowsBtn} aria-expanded={rows} onClick={() => setRows(r => !r)}>{rows ? "Hide rows" : `Rows (${table.rows.length})`}</button>
    {rows && <div className={styles.raw}><table cellPadding={6}>
      <thead><tr>{table.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
      <tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j}>{String(v ?? "—")}</td>)}</tr>)}</tbody>
    </table></div>}
  </div>;
}
