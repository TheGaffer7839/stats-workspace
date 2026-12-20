"use client";
import {ArrowLeftRight} from "lucide-react";
import styles from "./butterfly.module.css";

export interface ButterflyRow {measure: string; unit: string; a: number; b: number; lead?: string}

const num = (v: number) => Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : (+v.toPrecision(3)).toLocaleString();
const withUnit = (v: number, u: string) => u === "%" ? num(v) + "%" : u.startsWith("$") || u.startsWith("€") || u.startsWith("£")
  ? u[0] + num(v) + u.slice(1).replace(/^\s+/, " ") : num(v) + (u ? " " + u : "");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Two things mirrored: A to the left, B to the right, one row per measure. Each row is scaled on its own, so a
 *  measure in grams is never drawn on the same axis as one in calories. */
export default function Butterfly({things, rows, title, basis}: {things: [string, string]; rows: ButterflyRow[]; title?: string; basis?: string}) {
  const [a, b] = things;
  const lead = (r: ButterflyRow) => r.lead ?? (r.a > r.b ? a : r.b > r.a ? b : "");
  const na = rows.filter(r => lead(r) === a).length, nb = rows.filter(r => lead(r) === b).length;
  return <figure className={styles.wrap} data-testid="butterfly">
    <figcaption className={styles.head}>
      <span className={styles.title}><ArrowLeftRight size={15}/>{title ?? `${cap(a)} vs ${cap(b)}`}</span>
      {basis && <span className={styles.basis}>{basis}</span>}
    </figcaption>
    <div className={styles.score} aria-label={`${a} higher on ${na}, ${b} higher on ${nb}`}>
      <span data-side="a"><b>{na}</b><small>{cap(a)} higher</small></span>
      <i className={styles.scoreBar} aria-hidden><em style={{flex: `${na || .0001} 1 0`}} data-side="a"/><em style={{flex: `${rows.length - na - nb || .0001} 1 0`}}/><em style={{flex: `${nb || .0001} 1 0`}} data-side="b"/></i>
      <span data-side="b"><b>{nb}</b><small>{cap(b)} higher</small></span>
    </div>
    <div className={styles.legend}><span data-side="a">{cap(a)}</span><span>Measure</span><span data-side="b">{cap(b)}</span></div>
    <ul className={styles.rows}>
      {rows.map((r, i) => {
        const top = Math.max(Math.abs(r.a), Math.abs(r.b)) || 1;
        const l = lead(r);
        return <li key={r.measure + r.unit + i} style={{"--i": i} as React.CSSProperties}>
          <span className={styles.side} data-side="a" data-lead={l === a || undefined}>
            <b>{withUnit(r.a, r.unit)}</b><i style={{width: Math.max(2, Math.abs(r.a) / top * 100) + "%"}}/>
          </span>
          <span className={styles.measure} title={r.unit ? `${r.measure} (${r.unit})` : r.measure}>{cap(r.measure)}<small>{r.unit || "—"}</small></span>
          <span className={styles.side} data-side="b" data-lead={l === b || undefined}>
            <i style={{width: Math.max(2, Math.abs(r.b) / top * 100) + "%"}}/><b>{withUnit(r.b, r.unit)}</b>
          </span>
        </li>;
      })}
    </ul>
    <p className={styles.note}>Each row has its own scale, so units never mix. Higher isn&apos;t always better: read each measure.</p>
  </figure>;
}
