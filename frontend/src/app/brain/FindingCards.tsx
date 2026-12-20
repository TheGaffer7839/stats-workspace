"use client";
import {useMemo, useState} from "react";
import {ArrowUpRight, Check, X, Minus, Info, Calculator} from "lucide-react";
import {labelFigures, isLabelled, keyOf, type Figure} from "@/lib/figureLabels";
import styles from "./findingCards.module.css";

type Cell = unknown;
interface Table {columns: string[]; rows: Cell[][]}
interface Quote {url: string; title: string}
interface Card {i: number; finding: string; main: Figure | null; extra: Figure[]; side: string; source: string; url: string | null}
interface Point {card: Card; fig: Figure}

const SIDE: Record<string, {label: string; Icon: typeof Check}> = {
  for: {label: "Backs it", Icon: Check}, against: {label: "Goes against", Icon: X},
  mixed: {label: "Mixed", Icon: Minus}, context: {label: "Context", Icon: Info}, computed: {label: "Calculated", Icon: Calculator},
};

/** The numbers listed in a findings row's figures cell ("2.769, 2.699"). */
function listed(cell: Cell): number[] {
  return String(cell ?? "").split(/,\s+/).map(s => Number(s.trim().replace(/,/g, ""))).filter(Number.isFinite);
}
/** A card's figures: only those the sentence itself labels, and (when the row lists figures) only listed ones. */
function labelled(finding: string, cell: Cell): Figure[] {
  const list = listed(cell);
  return labelFigures(finding).filter(f => isLabelled(f) && (!list.length || list.some(v => Math.abs(v - f.value) < 1e-9)));
}
const caption = (f: Figure) => f.ratio ? `${f.ratio}${f.outcome ? " · " + f.outcome : ""}` : f.measure;
const ratioKey = (f: Figure) => f.ratio && f.outcome ? `${f.ratio}|${keyOf(f.outcome)}` : "";
const unitKey = (f: Figure) => !f.ratio && f.unit && f.measure ? `${f.unit}|${keyOf(f.measure)}` : "";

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

/** Findings as visual cards: a figure is shown big only with its measure and unit (or, for a ratio, its type and what
 *  1 means); otherwise the card leads with its sentence. Strips line up only like with like: figures of the same measure
 *  in the same unit, or ratios of the same type about the same outcome. The raw rows stay one tap away. */
export default function FindingCards({table, quotes}: {table: Table; quotes?: Quote[]}) {
  const [open, setOpen] = useState<number | null>(null);
  const [rows, setRows] = useState(false);
  const {cards, strips} = useMemo(() => {
    const c = (n: string) => table.columns.indexOf(n);
    const urlOf = new Map((quotes ?? []).map(q => [q.title, safe(q.url)]));
    const cards: Card[] = table.rows.map((r, i) => {
      const source = String(r[c("source")] ?? ""), finding = String(r[c("finding")] ?? "");
      const figs = labelled(finding, r[c("figures")]);
      return {i, finding, main: figs[0] ?? null, extra: figs.slice(1, 3), side: String(r[c("side")] ?? "context"),
        source, url: urlOf.get(source) ?? safe(source)};
    }).filter(k => k.finding);
    const by = new Map<string, Point[]>();
    for (const card of cards) {
      const f = card.main;
      const key = f && (ratioKey(f) || unitKey(f));
      if (key) by.set(key, [...(by.get(key) ?? []), {card, fig: f}]);
    }
    const strips = [...by.entries()].filter(([, v]) => v.length >= 2).sort((a, b) => b[1].length - a[1].length).slice(0, 2)
      .map(([key, points]) => ({key, ratio: points[0].fig.ratio, points}));
    return {cards, strips};
  }, [table, quotes]);
  const scales = new Map(strips.map(s => {
    const vals = s.points.flatMap(p => [p.fig.value, ...(p.fig.range ?? [])]);
    if (!s.ratio) return [s.key, {min: Math.min(0, ...vals), max: Math.max(...vals)}];
    const lo = Math.min(1, ...vals), hi = Math.max(1, ...vals), pad = (hi - lo) * .08 || .05;
    return [s.key, {min: +(lo - pad).toFixed(2), max: +(hi + pad).toFixed(2)}];
  }));
  const pos = (k: string, v: number) => { const s = scales.get(k)!; return s.max === s.min ? 50 : (v - s.min) / (s.max - s.min) * 100; };
  const stripOf = new Map(strips.flatMap(s => s.points.map(p => [p.card.i, s.key] as const)));
  const sides = cards.reduce<Record<string, number>>((m, k) => (m[k.side] = (m[k.side] ?? 0) + 1, m), {});

  return <div className={styles.wrap} data-testid="finding-cards">
    <div className={styles.tally} aria-label="Findings by side">
      {Object.entries(sides).map(([s, n]) => <span key={s} className={styles.tallySeg} data-side={s} style={{flex: `${n} 1 auto`}}
        title={`${n} ${SIDE[s]?.label ?? s}`}><b>{n}</b> {SIDE[s]?.label ?? s}</span>)}
    </div>
    {strips.map(({key, ratio, points}) => {
      const f0 = points[0].fig;
      return <figure key={key} className={styles.strip} data-testid={ratio ? "ratio-strip" : "unit-strip"}>
        <figcaption>{ratio
          ? <><b>{ratio[0].toUpperCase() + ratio.slice(1)}s</b> for {f0.outcome}, {points.length} sources <span>· 1 = no difference · lines show each 95% range</span></>
          : <><b>{f0.measure[0].toUpperCase() + f0.measure.slice(1)}</b> in {f0.unit} across {points.length} sources</>}</figcaption>
        {ratio ? <div className={styles.rows}>{points.map(({card, fig}, i) =>
          <div key={card.i} className={styles.row} data-side={card.side} style={{"--i": i} as React.CSSProperties}
            title={`${fig.text}${fig.range ? ` (${fig.range[0]}–${fig.range[1]})` : ""} · ${card.source}`}>
            <span className={styles.rowLabel}>{card.url ? host(card.url) : short(card.source, 22)}</span>
            <span className={styles.track}>
              <span className={styles.one} style={{left: pos(key, 1) + "%"}}/>
              {fig.range && <span className={styles.whisker} style={{left: pos(key, fig.range[0]) + "%", width: pos(key, fig.range[1]) - pos(key, fig.range[0]) + "%"}}/>}
              <span className={styles.tick} style={{left: pos(key, fig.value) + "%"}}/>
            </span>
            <b className={styles.rowValue}>{fig.value}</b>
          </div>)}</div>
        : <div className={styles.axis}>
          {(() => {
            // Labels alternate above and below in order along the axis; one too close to the last on its side is left to the tooltip.
            const order = points.map((p, i) => ({p, i, x: pos(key, p.fig.value)})).sort((a, b) => a.x - b.x);
            const last = [-100, -100];
            const seen = new Set<number>();
            const show = new Map(order.map(({p, i, x}, k) => {
              const side = k % 2, ok = !seen.has(p.fig.value) && x - last[side] >= 18;
              seen.add(p.fig.value); if (ok) last[side] = x; return [i, {ok, side}];
            }));
            return points.map(({card, fig}, i) => <span key={card.i} className={styles.dot} data-side={card.side}
              style={{left: pos(key, fig.value) + "%", "--i": i} as React.CSSProperties} title={`${fig.text} · ${card.source}`}>
              <i/>{show.get(i)!.ok && <small style={{top: show.get(i)!.side ? 16 : -22}}>{fig.text.length > 14 ? fig.value.toLocaleString() : fig.text}</small>}</span>);
          })()}
        </div>}
        <div className={styles.ends} data-rows={ratio ? true : undefined}><span>{scales.get(key)!.min.toLocaleString()}</span>
          {ratio && <span className={styles.oneLabel} style={{left: pos(key, 1) + "%"}}>1</span>}<span>{scales.get(key)!.max.toLocaleString()}</span></div>
      </figure>;
    })}
    <div className={styles.cards}>{cards.map((k, n) => {
      const S = SIDE[k.side] ?? SIDE.context;
      const full = open === k.i;
      const m = k.main;
      return <article key={k.i} className={styles.card} data-side={k.side} data-lead={m ? "figure" : "sentence"} style={{"--i": n} as React.CSSProperties}>
        <header>
          <span className={styles.badge} data-side={k.side}><S.Icon size={12}/>{S.label}</span>
          {k.source && (k.url ? <a className={styles.chip} href={k.url} target="_blank" rel="noreferrer" title={k.source}>{host(k.url) || short(k.source, 28)} <ArrowUpRight size={11}/></a>
            : <span className={styles.chip} title={k.source}>{short(k.source, 28)}</span>)}
        </header>
        {m && <div className={styles.figure}>
          <span className={styles.big}>{m.text.length > 18 ? m.value.toLocaleString() + (m.unit ? " " + m.unit : "") : m.text}</span>
          <span className={styles.what}>{caption(m)}{m.ratio && <em> · 1 = no difference{m.range ? ` · range ${m.range[0]}–${m.range[1]}` : ""}</em>}</span>
          {k.extra.length > 0 && <span className={styles.more}>{k.extra.map(f => `${f.text} ${caption(f)}`).join(" · ")}</span>}
        </div>}
        {m && stripOf.has(k.i) && <span className={styles.bar} aria-hidden><i style={{width: Math.max(3, pos(stripOf.get(k.i)!, m.value)) + "%"}}/></span>}
        <p className={styles.text}>{full ? k.finding : short(k.finding, m ? 130 : 220)}
          {k.finding.length > (m ? 130 : 220) && <button type="button" className={styles.toggle} onClick={() => setOpen(full ? null : k.i)}>{full ? "Less" : "Read all"}</button>}</p>
      </article>;
    })}</div>
    <button type="button" className={styles.rowsBtn} aria-expanded={rows} onClick={() => setRows(r => !r)}>{rows ? "Hide rows" : `Rows (${table.rows.length})`}</button>
    {rows && <div className={styles.raw}><table cellPadding={6}>
      <thead><tr>{table.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
      <tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j}>{String(v ?? "—")}</td>)}</tr>)}</tbody>
    </table></div>}
  </div>;
}
