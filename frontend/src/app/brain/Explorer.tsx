"use client";
import {PickMark} from "./PickMark";
import {useContext, useMemo, useRef, useState} from "react";
import {ArrowUpRight, RotateCcw, Sparkles, TrendingUp} from "lucide-react";
import {explorable, fmt, trend, xLabel, type Analysis, type DataTable, type Explorable, type Point} from "./explore";
import styles from "./explorer.module.css";

const COLORS = ["var(--bp-accent)", "var(--bp-ink)", "var(--bp-bright)", "#667788", "#155280", "#88afcb", "#394957", "#bad1e2"];
const W = 720, H = 300, PAD = {l: 54, r: 18, t: 18, b: 34};

/** True when the answer carries enough of its own data to explore in the page. */
export function canExplore(data?: DataTable | null, chartKind?: string | null) {return Boolean(explorable(data, chartKind));}

export default function Explorer({data, chartKind, analysis}: {
  data: DataTable; chartKind?: string | null; analysis?: Analysis | null;
}) {
  const ex = useMemo(() => explorable(data, chartKind), [data, chartKind]);
  if (!ex) return null;
  return ex.mode === "time"
    ? <TimeExplorer ex={ex} analysis={analysis}/>
    : <CompareExplorer ex={ex} analysis={analysis}/>;
}

/* ---------------------------------------- over time ---------------------------------------- */

function TimeExplorer({ex, analysis}: {ex: Explorable; analysis?: Analysis | null;}) {
  const xs = useMemo(() => [...new Set(ex.series.flatMap(s => s.points.map(p => p.x)))].sort((a, b) => a - b), [ex]);
  const [range, setRange] = useState<[number, number]>([0, xs.length - 1]);
  const [shown, setShown] = useState<string[]>(() => ex.series.slice(0, 4).map(s => s.thing));
  const [selectedView, setView] = useState<"values" | "change">("values");
  const hasRanges = ex.series.some(s => s.points.some(p => p.low !== undefined));
  const view = hasRanges ? "values" : selectedView;
  const [showTrend, setShowTrend] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [picked, setPicked] = useState<{thing: string; p: Point} | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const lo = xs[range[0]], hi = xs[range[1]];
  const full = range[0] === 0 && range[1] === xs.length - 1;
  const visible = ex.series.filter(s => shown.includes(s.thing)).map(s => {
    const pts = s.points.filter(p => p.x >= lo && p.x <= hi);
    const values = view === "change" ? pts.slice(1).map((p, i) => ({...p, y: p.y - pts[i].y})) : pts;
    return {thing: s.thing, color: COLORS[ex.series.indexOf(s) % COLORS.length], points: values};
  }).filter(s => s.points.length);

  const all = visible.flatMap(s => s.points);
  let yMin = Math.min(...all.map(p => p.low ?? p.y)), yMax = Math.max(...all.map(p => p.high ?? p.y));
  if (view === "change" || yMin > 0 && yMin / (yMax || 1) < 0.35) yMin = Math.min(0, yMin);
  if (yMin === yMax) {yMin -= 1; yMax += 1;}
  const padY = (yMax - yMin) * 0.08; yMax += padY; if (yMin !== 0) yMin -= padY;
  const xMin = view === "change" && visible[0] ? Math.min(...all.map(p => p.x)) : lo;
  const xMax = hi === xMin ? xMin + 1 : hi;
  const sx = (x: number) => PAD.l + ((x - xMin) / (xMax - xMin || 1)) * (W - PAD.l - PAD.r);
  const sy = (y: number) => PAD.t + (1 - (y - yMin) / (yMax - yMin)) * (H - PAD.t - PAD.b);
  const ticks = Array.from({length: 5}, (_, i) => yMin + (i * (yMax - yMin)) / 4);
  const xTicks = pickTicks(all.map(p => p.x));
  const fit = !hasRanges && showTrend && view === "values" && visible[0] ? trend(visible[0].points) : null;
  const du = ex.unit === "%" ? " points" : ex.unit;   // a change in a percentage is in points
  const choose = useContext(PickMark);
  const hoverX = hover === null ? null : nearest(all.map(p => p.x), hover);
  const summary = visible.map(s => {
    const a = s.points[0], b = s.points[s.points.length - 1];
    return {thing: s.thing, color: s.color, text: view === "change"
      ? `biggest move ${signed(maxBy(s.points, p => Math.abs(p.y)).y, du)} in ${xLabel(maxBy(s.points, p => Math.abs(p.y)).x)}`
      : `${displayPoint(a, ex.unit)} in ${xLabel(a.x)} → ${displayPoint(b, ex.unit)} in ${xLabel(b.x)}${hasRanges ? "" : change(a.y, b.y, ex.unit)}`};
  });

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = svgRef.current?.getBoundingClientRect();
    if (!box) return;
    const vx = ((e.clientX - box.left) / box.width) * W;
    setHover(xMin + ((vx - PAD.l) / (W - PAD.l - PAD.r)) * (xMax - xMin));
  };
  const select = (thing: string, p: Point) => {
    setPicked({thing,p});
    choose(ex.series.length === 1 ? p.label : thing + " · " + p.label);
  };
  const onClick = () => {
    if (hoverX === null) return;
    const s = visible[0];
    const p = s?.points.find(q => q.x === hoverX);
    if (p) select(s.thing,p);
  };

  return <div className={styles.explorer}>
    <div className={styles.bar}>
      <div className={styles.segment} role="group" aria-label="What to plot">
        <button type="button" aria-pressed={view === "values"} onClick={() => setView("values")}>Values</button>
        <button type="button" aria-pressed={view === "change"} disabled={hasRanges} onClick={() => setView("change")}>Change each reading</button>
      </div>
      <button type="button" className={styles.toggle} aria-pressed={!hasRanges && showTrend} onClick={() => setShowTrend(t => !t)} disabled={view === "change" || hasRanges}>
        <TrendingUp size={13}/> Trend line</button>
      {ex.series.length > 1 && <div className={styles.things} role="group" aria-label="Series">
        {ex.series.map((s, i) => <button key={s.thing} type="button" aria-pressed={shown.includes(s.thing)}
          style={{"--c": COLORS[i % COLORS.length]} as React.CSSProperties}
          onClick={() => setShown(v => v.includes(s.thing) ? (v.length > 1 ? v.filter(t => t !== s.thing) : v) : [...v, s.thing])}>
          <i/>{s.thing}</button>)}
      </div>}
    </div>

    <div className={styles.plot}>
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Chart of ${visible.map(s => s.thing).join(", ")}`}
        onPointerMove={onMove} onPointerLeave={() => setHover(null)} onClick={onClick}>
        {ticks.map((t, i) => <g key={i}><line x1={PAD.l} x2={W - PAD.r} y1={sy(t)} y2={sy(t)} className={styles.grid}/>
          <text x={PAD.l - 8} y={sy(t) + 4} className={styles.yTick}>{view === "change" ? signed(t, "") : fmt(t, ex.unit === "%" ? "%" : "")}</text></g>)}
        {xTicks.map(x => <text key={x} x={sx(x)} y={H - 10} className={styles.xTick}>{xLabel(x)}</text>)}
        {view === "change" && <line x1={PAD.l} x2={W - PAD.r} y1={sy(0)} y2={sy(0)} className={styles.zero}/>}
        {view === "change" ? visible.map((s, si) => s.points.map(p => {
          const bw = Math.max(4, Math.min(26, (W - PAD.l - PAD.r) / (s.points.length * visible.length) - 4));
          const x = sx(p.x) - (bw * visible.length) / 2 + si * bw;
          return <rect key={s.thing + p.x} x={x} width={bw - 2} y={Math.min(sy(p.y), sy(0))} height={Math.abs(sy(p.y) - sy(0))}
            onClick={e=>{e.stopPropagation();select(s.thing,p);}} rx={3} fill={s.color} className={styles.barRect} opacity={hoverX === p.x ? 1 : .78}/>;
        })) : visible.map(s => <g key={s.thing + lo + hi}>
          <path d={area(s.points, sx, sy, yMin)} fill={s.color} className={styles.area}/>
          <path d={line(s.points, sx, sy)} stroke={s.color} className={styles.line} pathLength={1}/>
          {s.points.map(p => p.low !== undefined && <line key={`range-${p.x}`} x1={sx(p.x)} x2={sx(p.x)} y1={sy(p.low)} y2={sy(p.high!)} stroke={s.color} strokeWidth={3}/>)}
          {s.points.map(p => <circle key={p.x} cx={sx(p.x)} cy={sy(p.y)} style={{cursor:"pointer"}} onClick={e=>{e.stopPropagation();select(s.thing,p);}}
            r={picked?.p.x === p.x && picked.thing === s.thing ? 7 : hoverX === p.x ? 5.5 : 3}
            fill="var(--bp-panel)" stroke={s.color} strokeWidth={2} className={styles.dot}><title>{s.thing} · {p.label} · {p.y} {ex.unit}</title></circle>)}
        </g>)}
        {fit && <line x1={sx(xMin)} x2={sx(xMax)} y1={sy(fit.at(xMin))} y2={sy(fit.at(xMax))} className={styles.trend}/>}
        {hoverX !== null && <line x1={sx(hoverX)} x2={sx(hoverX)} y1={PAD.t} y2={H - PAD.b} className={styles.cross}/>}
      </svg>
      {hoverX !== null && <div className={styles.tip} style={{left: `${(sx(hoverX) / W) * 100}%`}}>
        <b>{xLabel(hoverX)}</b>
        {visible.map(s => {const p = s.points.find(q => q.x === hoverX); return p &&
          <span key={s.thing}><i style={{background: s.color}}/>{visible.length > 1 && <>{s.thing}: </>}{view === "change" ? signed(p.y, du) : p.low !== undefined ? displayPoint(p, ex.unit) : p.y + " " + ex.unit}</span>;})}
        {view === "values" && <small>Click to select and compare</small>}
      </div>}
    </div>

    {hasRanges && <p className={styles.hint}>Lines show midpoints of reported ranges; vertical marks show their bounds. Changes and fitted trends are disabled for ranged observations.</p>}
    <div className={styles.rangeRow}>
      <span>{xLabel(lo)}</span>
      <div className={styles.range}>
        <div className={styles.rangeFill} style={{left: `${(range[0] / Math.max(1, xs.length - 1)) * 100}%`, right: `${100 - (range[1] / Math.max(1, xs.length - 1)) * 100}%`}}/>
        <input type="range" min={0} max={xs.length - 1} value={range[0]} aria-label="Start"
          onChange={e => {const v = Math.min(Number(e.target.value), range[1] - 1); setRange([Math.max(0, v), range[1]]);}}/>
        <input type="range" min={0} max={xs.length - 1} value={range[1]} aria-label="End"
          onChange={e => {const v = Math.max(Number(e.target.value), range[0] + 1); setRange([range[0], Math.min(xs.length - 1, v)]);}}/>
      </div>
      <span>{xLabel(hi)}</span>
      {!full && <button type="button" className={styles.reset} onClick={() => setRange([0, xs.length - 1])}><RotateCcw size={12}/> Full period</button>}
    </div>

    <ul className={styles.summary}>
      {summary.map(s => <li key={s.thing}><i style={{background: s.color}}/><b>{s.thing}</b> {s.text}</li>)}
      {fit && <li><i className={styles.dash}/><b>Trend</b> {fit.slope >= 0 ? "rising" : "falling"} about {fmt(Math.abs(fit.slope), du.trim())} a year · fits {Math.round(fit.r2 * 100)}% of the movement</li>}
    </ul>
    {full && view === "values" && !!analysis?.findings?.length && <details className={styles.findings}>
      <summary><Sparkles size={12}/> What the numbers say ({analysis.findings.length})</summary>
      <ul>{analysis.findings.map(f => <li key={f}>{f}</li>)}</ul>
    </details>}

    {picked && <div className={styles.picked}>
      <div><b>{picked.thing}, {xLabel(picked.p.x)}: {displayPoint(picked.p, ex.unit)}</b>
        {picked.p.quote && !/\|.*\|/.test(picked.p.quote) && <q>{picked.p.quote.length > 160 ? picked.p.quote.slice(0, 160) + "…" : picked.p.quote}</q>}
        {picked.p.url && <a href={picked.p.url} target="_blank" rel="noreferrer">{picked.p.source || "Source"} <ArrowUpRight size={11}/></a>}</div>
      <button type="button" className={styles.close} aria-label="Close" onClick={() => setPicked(null)}>×</button>
    </div>}
  </div>;
}

/* ---------------------------------------- head to head ---------------------------------------- */

function CompareExplorer({ex, analysis}: {ex: Explorable; analysis?: Analysis | null}) {
  const items = ex.series.map((s, i) => ({thing: s.thing, p: s.points[0], color: COLORS[i % COLORS.length]})).sort((a, b) => b.p.y - a.p.y);
  const [pair, setPair] = useState<[string, string]>([items[0].thing, items[1].thing]);
  const max = Math.max(...items.map(i => i.p.high ?? i.p.y));
  const spreadLow = Math.min(...items.map(i => i.p.low ?? i.p.y));
  const a = items.find(i => i.thing === pair[0])!, b = items.find(i => i.thing === pair[1])!;
  const choose = useContext(PickMark);
  const toggle = (t: string) => {choose(t); setPair(p => [t, p[0] === t ? p[1] : p[0]]);};
  return <div className={styles.explorer}>
    <ul className={styles.bars}>
      {items.map((it, n) => <li key={it.thing} role="button" tabIndex={0} aria-pressed={it.thing===pair[0]} data-on={pair.includes(it.thing)}
        title={it.thing + " · " + (it.p.low !== undefined ? displayPoint(it.p,ex.unit) : it.p.y + " " + ex.unit)}
        onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();toggle(it.thing);}}} onClick={() => toggle(it.thing)}
        style={{"--c": it.color, "--w": `${(it.p.y / max) * 100}%`, animationDelay: `${n * 70}ms`} as React.CSSProperties}>
        <span className={styles.barLabel}>{it.thing}</span>
        <span className={styles.barTrack}><span className={styles.barFill}/>
          {it.p.low !== undefined && <span className={styles.barRange} style={{left: `${(it.p.low / max) * 100}%`, width: `${((it.p.high! - it.p.low) / max) * 100}%`}}/>}</span>
        <b>{displayPoint(it.p, ex.unit)}</b>
      </li>)}
    </ul>
    {ex.spreadOf && <p className={styles.hint}>{items.length} readings give {ex.spreadOf} as {fmt(spreadLow, ex.unit)} to {fmt(max, ex.unit)}. These are estimates of one thing, not a trend.</p>}
    <div className={styles.versus}>
      <span><i style={{background: a.color}}/>{a.thing}</span><em>vs</em><span><i style={{background: b.color}}/>{b.thing}</span>
      <strong>{a.p.low !== undefined || b.p.low !== undefined ? "Reported range; no exact ratio or gap" : `${ratio(a.p.y, b.p.y)} · gap ${fmt(Math.abs(a.p.y - b.p.y), ex.unit)}`}</strong>
    </div>
    {items.length > 2 && <p className={styles.hint}>Click any two bars to put them head to head.</p>}
    {!!analysis?.findings?.length && <details className={styles.findings}>
      <summary><Sparkles size={12}/> What the numbers say ({analysis.findings.length})</summary>
      <ul>{analysis.findings.map(f => <li key={f}>{f}</li>)}</ul>
    </details>}
  </div>;
}

/* ---------------------------------------- helpers ---------------------------------------- */

function line(pts: Point[], sx: (x: number) => number, sy: (y: number) => number) {
  return pts.map((p, i) => `${i ? "L" : "M"}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join("");
}
function area(pts: Point[], sx: (x: number) => number, sy: (y: number) => number, base: number) {
  if (pts.length < 2) return "";
  return line(pts, sx, sy) + `L${sx(pts[pts.length - 1].x).toFixed(1)},${sy(base)}L${sx(pts[0].x).toFixed(1)},${sy(base)}Z`;
}
function nearest(xs: number[], x: number) {return xs.length ? xs.reduce((a, b) => Math.abs(b - x) < Math.abs(a - x) ? b : a) : null;}
function maxBy<T>(xs: T[], f: (t: T) => number) {return xs.reduce((a, b) => f(b) > f(a) ? b : a);}
function pickTicks(xs: number[]) {
  const u = [...new Set(xs)].sort((a, b) => a - b);
  if (u.length <= 7) return u;
  const step = Math.ceil(u.length / 6);
  const picked = u.filter((_, i) => i % step === 0);
  if (picked[picked.length - 1] !== u[u.length - 1]) {
    if (u.length - 1 - u.indexOf(picked[picked.length - 1]) < step / 2) picked.pop();   // keep the last label clear of its neighbour
    picked.push(u[u.length - 1]);
  }
  return picked;
}
function displayPoint(p: Point, unit: string) {
  return p.low !== undefined && p.high !== undefined ? `${fmt(p.low)}–${fmt(p.high, unit)}` : fmt(p.y, unit);
}
function signed(y: number, unit: string) {return (y > 0 ? "+" : "") + fmt(y, unit.trim() === "points" ? "" : unit) + (unit.trim() === "points" ? " points" : "");}
function change(a: number, b: number, unit: string) {
  if (unit === "%") {const d = b - a; return ` (${d >= 0 ? "+" : ""}${fmt(d)} points)`;}
  if (!a) return "";
  const pct = ((b - a) / Math.abs(a)) * 100;
  return ` (${pct >= 0 ? "+" : ""}${pct.toFixed(Math.abs(pct) >= 10 ? 0 : 1)}%)`;
}
function ratio(a: number, b: number) {
  if (!a || !b) return "—";
  const r = a / b;
  return r >= 1 ? `${r.toFixed(2)}× as much` : `${(1 / r).toFixed(2)}× less`;
}
