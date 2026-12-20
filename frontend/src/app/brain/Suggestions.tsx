"use client";
import {useEffect, useState} from "react";
import {ArrowRight, ArrowUpRight} from "lucide-react";
import type {NearBy, Sniffed, SniffPoint} from "./nearby";
import styles from "./suggestions.module.css";

const POLL_MS = 2500;
const GIVE_UP_MS = 180_000;
/** What was found for each question stays here, so going back to an earlier answer never starts over. */
const known = new Map<string, Sniffed>();

/** Other things worth checking, found nearby while the dig works. They pop in as their figures arrive. */
export default function Suggestions({claim, digging, onDig}: {claim: string; digging: boolean; onDig: (question: string) => void}) {
  const [found, setFound] = useState<Sniffed | null>(() => known.get(claim) ?? null);

  useEffect(() => {
    if (known.get(claim)?.state === "done") return;
    let timer = 0, stopped = false;
    const since = Date.now();
    const follow = async () => {
      try {
        const response = await fetch("/api/sniff", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({claim})});
        if (!response.ok) return;
        const next = await response.json() as Sniffed;
        if (stopped) return;
        known.set(claim, next);
        setFound(next);
        if (next.state === "done") return;
      } catch {/* try again below */}
      if (!stopped && Date.now() - since < GIVE_UP_MS) timer = window.setTimeout(follow, POLL_MS);
    };
    void follow();
    return () => {stopped = true; window.clearTimeout(timer);};
  }, [claim]);

  const list = found?.suggestions ?? [];
  // The sniffer works from the first second, but its cards wait until the answer is out.
  if (digging) return null;
  if (!list.length) return found && found.state !== "done"
    ? <p className={styles.sniffing} role="status"><span className={styles.paws} aria-hidden><i/><i/><i/></span>Sniffing around for things nearby</p> : null;
  return <section className={styles.near} aria-label="Worth checking next" data-testid="near">
    <header><h3>Worth checking next</h3>
      <p>Found nearby while the dig worked. Things that move together don’t always cause each other.</p></header>
    <div className={styles.cards}>{list.map(s => <Near key={s.question} item={s} digging={digging} onDig={onDig}/>)}</div>
  </section>;
}

function Near({item, digging, onDig}: {item: NearBy; digging: boolean; onDig: (question: string) => void}) {
  const place = /^(unknown|many|)$/i.test(item.place.trim()) ? "" : item.place;
  return <article className={styles.card}>
    <h4>Would you like to investigate {item.measure}{place ? " in " + place : ""}?</h4>
    <p>{item.question}</p>
    {item.assumes && <p className={styles.assumes}>{item.assumes}</p>}
    <Mini item={item}/>
    <p className={styles.figures}><b>{item.change}</b> {item.measure}{place ? `, ${place}` : ""}</p>
    <footer>
      <button type="button" disabled={digging} title={digging ? "Ready as soon as your answer is in" : undefined} onClick={() => onDig(item.question)}>
        Dig into this <ArrowRight size={13}/></button>
      <a href={item.source.url} target="_blank" rel="noreferrer" title={item.source.title}>Source <ArrowUpRight size={11}/></a>
    </footer>
  </article>;
}

const yearOf = (label: string) => Number(label.match(/(?:1[89]|20)\d\d/)?.[0] ?? NaN);

/** The figures in hand: a line when they run over time, bars when they compare places or groups. */
function Mini({item}: {item: NearBy}) {
  const marked = (p: SniffPoint) => p.label === item.a.label || p.label === item.b.label;
  const description = `${item.measure}: ${item.a.value} (${item.a.label}), ${item.b.value} (${item.b.label})`;
  if (item.over_time) {
    const points = item.points.filter(p => Number.isFinite(yearOf(p.label))).sort((p, q) => yearOf(p.label) - yearOf(q.label));
    const years = points.map(p => yearOf(p.label)), values = points.map(p => p.n);
    const spread = Math.max(...years) - Math.min(...years), low = Math.min(...values), high = Math.max(...values);
    const x = (i: number) => 14 + 232 * (spread ? (years[i] - years[0]) / spread : i / Math.max(1, points.length - 1));
    const y = (v: number) => high === low ? 40 : 60 - 36 * (v - low) / (high - low);
    const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.n).toFixed(1)}`).join(" ");
    return <svg className={styles.mini} viewBox="0 0 260 92" role="img" aria-label={description}>
      <path className={styles.line} d={path} pathLength={1}/>
      {points.map((p, i) => <g key={p.label}><circle cx={x(i)} cy={y(p.n)} r={marked(p) ? 4.5 : 2.2} className={marked(p) ? styles.mark : styles.dot}/>
        {marked(p) && <><text x={x(i)} y={y(p.n) - 10} textAnchor={x(i) < 60 ? "start" : x(i) > 200 ? "end" : "middle"} className={styles.value}>{p.value}</text>
          <text x={x(i)} y={86} textAnchor={x(i) < 60 ? "start" : x(i) > 200 ? "end" : "middle"}>{p.label.length > 14 ? yearOf(p.label) : p.label}</text></>}</g>)}
    </svg>;
  }
  const bars = [...item.points].sort((p, q) => Number(marked(q)) - Number(marked(p))).slice(0, 4).sort((p, q) => q.n - p.n);
  const top = Math.max(...bars.map(p => Math.abs(p.n)), 1e-9);
  return <div className={styles.bars} role="img" aria-label={description}>
    {bars.map(p => <div key={p.label} data-mark={marked(p) || undefined}><span>{p.label}</span>
      <i style={{"--w": `${Math.max(3, Math.abs(p.n) / top * 100)}%`} as React.CSSProperties}/><b>{p.value}</b></div>)}
  </div>;
}
