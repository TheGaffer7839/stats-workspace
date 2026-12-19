"use client";
import {useMemo, useRef, useState} from "react";
import {ArrowRight, ArrowUpRight, BarChart3, CircleDashed, RotateCcw, Sparkles, Table2, TrendingUp} from "lucide-react";
import CountUp from "@/components/reactbits/CountUp";
import SpotlightCard from "@/components/reactbits/SpotlightCard";
import {explorable, fmt, parseValue, trend, xLabel, type Analysis, type DataTable, type Explorable, type Point} from "./explore";
import styles from "./explorer.module.css";

const COLORS = ["#4f46e5", "#0f766e", "#d97706", "#2563eb", "#be185d", "#4d7c0f"];
const SPOTLIGHTS = [
  "rgba(79, 70, 229, 0.07)",
  "rgba(15, 118, 110, 0.07)",
  "rgba(217, 119, 6, 0.07)",
  "rgba(37, 99, 235, 0.07)",
  "rgba(190, 24, 93, 0.07)",
  "rgba(77, 124, 15, 0.07)",
];
const W = 720, H = 300, PAD = {l: 54, r: 18, t: 18, b: 34};

/** Spring-eased count-up for exact numeric hero figures; immediately shows ranges. */
function AnimatedFigure({value, unit, hasRange, fallback}: {value: number; unit: string; hasRange?: boolean; fallback: string}) {
  if (hasRange || !Number.isFinite(value)) return <>{fallback}</>;
  return <CountUp to={value} duration={0.65} format={n => fmt(n, unit)}/>;
}

/** True when the answer carries enough of its own data to explore in the page. */
export function canExplore(data?: DataTable | null, chartKind?: string | null) {return Boolean(explorable(data, chartKind));}

function safeUrl(url?: string | null): string | null {
  if (!url) return null;
  try {const u = new URL(url); return ["http:", "https:"].includes(u.protocol) && !u.username && !u.password ? u.href : null;}
  catch {return null;}
}

function cleanQuote(q?: string | null): string {
  const s = (q ?? "").trim();
  if (!s || /\|.*\|/.test(s)) return "";
  return s.length > 140 ? s.slice(0, 140).trimEnd() + "…" : s;
}

export default function Explorer({data, chartKind, analysis, missingFacts = [], onAsk, busy}: {
  data: DataTable; chartKind?: string | null; analysis?: Analysis | null; missingFacts?: string[]; onAsk: (question: string) => void; busy: boolean;
}) {
  const ex = useMemo(() => explorable(data, chartKind), [data, chartKind]);
  if (!ex) return null;
  return ex.mode === "time"
    ? <TimeExplorer ex={ex} analysis={analysis} onAsk={onAsk} busy={busy}/>
    : <CompareExplorer ex={ex} analysis={analysis} missingFacts={missingFacts}/>;
}

/** Structured scorecard + table for single-entity or partial answers (e.g. one side found, one missing). */
export function PartialCompareView({data, missingFacts = []}: {data: DataTable; missingFacts?: string[]}) {
  const col = (name: string) => data.columns.indexOf(name);
  const [ti, di, vi, ui, si, qi, li, lowi, highi, rawi] = ["thing", "date", "value", "unit", "source", "quote", "url", "low", "high", "raw_value"].map(col);
  if (ti < 0 || vi < 0 || !data.rows.length) return null;
  const rows = data.rows.map((r, i) => {
    const unit = ui >= 0 ? String(r[ui] ?? "").trim() : "";
    const parsed = parseValue(r[vi], unit);
    const low = lowi >= 0 && typeof r[lowi] === "number" ? r[lowi] as number : parsed?.low;
    const high = highi >= 0 && typeof r[highi] === "number" ? r[highi] as number : parsed?.high;
    const display = parsed
      ? (low !== undefined && high !== undefined && low < high ? `${fmt(low)}–${fmt(high, unit === "percent" ? "%" : unit)}` : fmt(parsed.y, unit === "percent" ? "%" : unit))
      : String(r[rawi] ?? r[vi] ?? "—");
    return {
      key: `${r[ti]}-${i}`,
      thing: String(r[ti] ?? "Value").trim() || "Value",
      date: di >= 0 ? String(r[di] ?? "").trim() : "",
      display,
      hasRange: low !== undefined && high !== undefined && low < high,
      source: si >= 0 ? String(r[si] ?? "").trim() : "",
      url: safeUrl(li >= 0 ? String(r[li] ?? "") : ""),
      quote: cleanQuote(qi >= 0 ? String(r[qi] ?? "") : ""),
      color: COLORS[i % COLORS.length],
      spotlight: SPOTLIGHTS[i % SPOTLIGHTS.length],
    };
  });

  return <div className={styles.explorer}>
    <div className={styles.scoreGrid}>
      {rows.map(r => <SpotlightCard key={r.key} className={styles.scoreCard} spotlightColor={r.spotlight} style={{"--c": r.color} as React.CSSProperties}>
        <div className={styles.scoreTop}>
          <span className={styles.scoreName}><i aria-hidden="true"/><span>{r.thing}</span></span>
          {r.date && <span className={styles.periodPill}>{r.date}</span>}
        </div>
        <div className={styles.scoreValue}>{r.display}</div>
        {r.quote && <p className={styles.scoreQuote}>“{r.quote}”</p>}
        <div className={styles.scoreFoot}>
          <span className={styles.verifiedTag}>Verified</span>
          {r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.source || "Source"} <ArrowUpRight size={11} aria-hidden="true"/></a>
            : r.source ? <span>{r.source}</span> : null}
        </div>
      </SpotlightCard>)}
      {missingFacts.map(m => <div key={m} className={`${styles.scoreCard} ${styles.scoreMissing}`}>
        <div className={styles.scoreTop}>
          <span className={styles.scoreName}><CircleDashed size={13} aria-hidden="true"/><span>{m}</span></span>
        </div>
        <div className={styles.missingValue}>Not found yet</div>
        <div className={styles.scoreFoot}><span className={styles.missingTag}>Missing evidence</span></div>
      </div>)}
    </div>
    <div className={styles.tableWrap}>
      <table className={styles.compTable}>
        <thead><tr><th scope="col">Subject</th><th scope="col">Value</th><th scope="col">Period</th><th scope="col">Source</th></tr></thead>
        <tbody>
          {rows.map(r => <tr key={r.key}>
            <td className={styles.cellName}><i style={{background: r.color}} aria-hidden="true"/><span>{r.thing}</span></td>
            <td className={styles.cellVal}><strong>{r.display}</strong></td>
            <td className={styles.cellMuted}>{r.date || "—"}</td>
            <td className={styles.cellSource}>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.source || "Link"} <ArrowUpRight size={11} aria-hidden="true"/></a> : (r.source || "—")}</td>
          </tr>)}
          {missingFacts.map(m => <tr key={"m-" + m} className={styles.rowMissing}>
            <td className={styles.cellName}><CircleDashed size={12} aria-hidden="true"/><span>{m}</span></td>
            <td><span className={styles.missingTag}>Not found</span></td>
            <td className={styles.cellMuted}>—</td>
            <td className={styles.cellMuted}>—</td>
          </tr>)}
        </tbody>
      </table>
    </div>
  </div>;
}

/* ---------------------------------------- over time ---------------------------------------- */

function TimeExplorer({ex, analysis, onAsk, busy}: {ex: Explorable; analysis?: Analysis | null; onAsk: (q: string) => void; busy: boolean}) {
  const xs = useMemo(() => [...new Set(ex.series.flatMap(s => s.points.map(p => p.x)))].sort((a, b) => a - b), [ex]);
  const [range, setRange] = useState<[number, number]>([0, xs.length - 1]);
  const [shown, setShown] = useState<string[]>(() => ex.series.slice(0, 4).map(s => s.thing));
  const [selectedView, setView] = useState<"values" | "change" | "table">("values");
  const hasRanges = ex.series.some(s => s.points.some(p => p.low !== undefined));
  const view = hasRanges && selectedView === "change" ? "values" : selectedView;
  const [showTrend, setShowTrend] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [picked, setPicked] = useState<{thing: string; p: Point} | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const lo = xs[range[0]], hi = xs[range[1]];
  const full = range[0] === 0 && range[1] === xs.length - 1;
  const visible = ex.series.filter(s => shown.includes(s.thing)).map(s => {
    const pts = s.points.filter(p => p.x >= lo && p.x <= hi);
    const values = view === "change" ? pts.slice(1).map((p, i) => ({...p, y: p.y - pts[i].y})) : pts;
    return {thing: s.thing, color: COLORS[ex.series.indexOf(s) % COLORS.length], points: values, rawPoints: pts};
  }).filter(s => s.points.length);

  const primary = visible[0];
  const pFirst = primary?.rawPoints[0];
  const pLast = primary?.rawPoints[primary.rawPoints.length - 1];
  const pPeak = primary ? maxBy(primary.rawPoints, p => p.y) : null;
  const pDelta = pFirst && pLast && !hasRanges ? pLast.y - pFirst.y : null;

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
  const drill = analysis?.offers.find(o => o.kind === "drill") as {label: string; question: string} | undefined;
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
  const onClick = () => {
    if (hoverX === null) return;
    const s = visible[0];
    const p = s?.points.find(q => q.x === hoverX);
    if (p) setPicked({thing: s.thing, p});
  };

  return <div className={styles.explorer}>
    {primary && pFirst && pLast && pPeak && <div className={styles.kpiStrip}>
      <div className={styles.kpiTile}><span>Start · {xLabel(pFirst.x)}</span><strong>{displayPoint(pFirst, ex.unit)}</strong></div>
      <div className={styles.kpiTile}><span>Latest · {xLabel(pLast.x)}</span><strong>{displayPoint(pLast, ex.unit)}</strong></div>
      <div className={styles.kpiTile} data-tone={pDelta === null ? "neutral" : pDelta >= 0 ? "up" : "down"}>
        <span>Net change</span>
        <strong>{pDelta === null ? "Range" : `${signed(pDelta, du)}${pFirst.y && ex.unit !== "%" ? ` (${((pDelta / Math.abs(pFirst.y)) * 100 >= 0 ? "+" : "")}${((pDelta / Math.abs(pFirst.y)) * 100).toFixed(1)}%)` : ""}`}</strong>
      </div>
      <div className={styles.kpiTile}><span>Peak · {xLabel(pPeak.x)}</span><strong>{displayPoint(pPeak, ex.unit)}</strong></div>
    </div>}

    <div className={styles.bar}>
      <div className={styles.segment} role="group" aria-label="What to plot">
        <button type="button" aria-pressed={view === "values"} onClick={() => setView("values")}>Chart</button>
        <button type="button" aria-pressed={view === "change"} disabled={hasRanges} onClick={() => setView("change")}>Step change</button>
        <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}><Table2 size={12} aria-hidden="true"/> Table</button>
      </div>
      {view !== "table" && <button type="button" className={styles.toggle} aria-pressed={!hasRanges && showTrend} onClick={() => setShowTrend(t => !t)} disabled={view === "change" || hasRanges}>
        <TrendingUp size={13} aria-hidden="true"/> Trend line</button>}
      {ex.series.length > 1 && <div className={styles.things} role="group" aria-label="Series">
        {ex.series.map((s, i) => <button key={s.thing} type="button" aria-pressed={shown.includes(s.thing)}
          style={{"--c": COLORS[i % COLORS.length]} as React.CSSProperties}
          onClick={() => setShown(v => v.includes(s.thing) ? (v.length > 1 ? v.filter(t => t !== s.thing) : v) : [...v, s.thing])}>
          <i aria-hidden="true"/>{s.thing}</button>)}
      </div>}
    </div>

    {view === "table" ? <div className={styles.tableWrap}>
      <table className={styles.compTable}>
        <thead><tr><th scope="col">Period</th>{visible.map(s => <th scope="col" key={s.thing}>{visible.length > 1 ? s.thing : "Value"}</th>)}<th scope="col">Source</th></tr></thead>
        <tbody>
          {xs.filter(x => x >= lo && x <= hi).map(x => {
            const firstPt = visible.map(s => s.rawPoints.find(p => p.x === x)).find(Boolean);
            const url = safeUrl(firstPt?.url);
            return <tr key={x}>
              <td className={styles.cellName}>{xLabel(x)}</td>
              {visible.map(s => {
                const pt = s.rawPoints.find(p => p.x === x);
                return <td key={s.thing} className={styles.cellVal}>{pt ? <strong>{displayPoint(pt, ex.unit)}</strong> : "—"}</td>;
              })}
              <td>{url ? <a href={url} target="_blank" rel="noreferrer">{firstPt?.source || "Source"} <ArrowUpRight size={11} aria-hidden="true"/></a> : (firstPt?.source || "—")}</td>
            </tr>;
          })}
        </tbody>
      </table>
    </div> : <div className={styles.plot}>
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
            rx={3} fill={s.color} className={styles.barRect} opacity={hoverX === p.x ? 1 : .78}/>;
        })) : visible.map(s => <g key={s.thing + lo + hi}>
          <path d={area(s.points, sx, sy, yMin)} fill={s.color} className={styles.area}/>
          <path d={line(s.points, sx, sy)} stroke={s.color} className={styles.line} pathLength={1}/>
          {s.points.map(p => p.low !== undefined && <line key={`range-${p.x}`} x1={sx(p.x)} x2={sx(p.x)} y1={sy(p.low)} y2={sy(p.high!)} stroke={s.color} strokeWidth={3}/>)}
          {s.points.map(p => <circle key={p.x} cx={sx(p.x)} cy={sy(p.y)} r={hoverX === p.x ? 5.5 : 3}
            fill="#fff" stroke={s.color} strokeWidth={2} className={styles.dot}/>)}
        </g>)}
        {fit && <line x1={sx(xMin)} x2={sx(xMax)} y1={sy(fit.at(xMin))} y2={sy(fit.at(xMax))} className={styles.trend}/>}
        {hoverX !== null && <line x1={sx(hoverX)} x2={sx(hoverX)} y1={PAD.t} y2={H - PAD.b} className={styles.cross}/>}
      </svg>
      {hoverX !== null && <div className={styles.tip} style={{left: `${(sx(hoverX) / W) * 100}%`}}>
        <b>{xLabel(hoverX)}</b>
        {visible.map(s => {const p = s.points.find(q => q.x === hoverX); return p &&
          <span key={s.thing}><i style={{background: s.color}}/>{visible.length > 1 && <>{s.thing}: </>}{view === "change" ? signed(p.y, du) : displayPoint(p, ex.unit)}</span>;})}
        {view === "values" && <small>Click for the source</small>}
      </div>}
    </div>}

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
      {!full && <button type="button" className={styles.reset} onClick={() => setRange([0, xs.length - 1])}><RotateCcw size={12} aria-hidden="true"/> Full period</button>}
    </div>

    <ul className={styles.summary}>
      {summary.map(s => <li key={s.thing}><i style={{background: s.color}} aria-hidden="true"/><b>{s.thing}</b> {s.text}</li>)}
      {fit && <li><i className={styles.dash} aria-hidden="true"/><b>Trend</b> {fit.slope >= 0 ? "rising" : "falling"} about {fmt(Math.abs(fit.slope), du.trim())} a year · fits {Math.round(fit.r2 * 100)}% of the movement</li>}
    </ul>
    {full && view === "values" && !!analysis?.findings?.length && <details className={styles.findings}>
      <summary><Sparkles size={12} aria-hidden="true"/> What the numbers say ({analysis.findings.length})</summary>
      <ul>{analysis.findings.map(f => <li key={f}>{f}</li>)}</ul>
    </details>}

    {picked && <div className={styles.picked}>
      <div><b>{picked.thing}, {xLabel(picked.p.x)}: {displayPoint(picked.p, ex.unit)}</b>
        {picked.p.quote && !/\|.*\|/.test(picked.p.quote) && <q>{picked.p.quote.length > 160 ? picked.p.quote.slice(0, 160) + "…" : picked.p.quote}</q>}
        {safeUrl(picked.p.url) && <a href={safeUrl(picked.p.url)!} target="_blank" rel="noreferrer">{picked.p.source || "Source"} <ArrowUpRight size={11} aria-hidden="true"/></a>}</div>
      {drill && <button type="button" disabled={busy} onClick={() => onAsk(retarget(drill.question, picked.p.x))}>
        See {xLabel(picked.p.x)} month by month <ArrowRight size={13} aria-hidden="true"/></button>}
      <button type="button" className={styles.close} aria-label="Close source detail" onClick={() => setPicked(null)}>×</button>
    </div>}
  </div>;
}

/* ---------------------------------------- head to head ---------------------------------------- */

function CompareExplorer({ex, analysis, missingFacts = []}: {ex: Explorable; analysis?: Analysis | null; missingFacts?: string[]}) {
  const items = ex.series.map((s, i) => ({
    thing: s.thing,
    p: s.points[0],
    color: COLORS[i % COLORS.length],
    spotlight: SPOTLIGHTS[i % SPOTLIGHTS.length],
  })).sort((a, b) => b.p.y - a.p.y);
  const [pair, setPair] = useState<[string, string]>([items[0].thing, items[1].thing]);
  const [mode, setMode] = useState<"table" | "bars">("table");
  const max = Math.max(...items.map(i => i.p.high ?? i.p.y), 1e-9);
  const spreadLow = Math.min(...items.map(i => i.p.low ?? i.p.y));
  const a = items.find(i => i.thing === pair[0]) ?? items[0];
  const b = items.find(i => i.thing === pair[1]) ?? items[1];
  const toggle = (t: string) => setPair(p => p.includes(t) ? p : [p[1], t]);
  const exactCompare = a.p.low === undefined && b.p.low === undefined;

  return <div className={styles.explorer}>
    <div className={styles.bar}>
      <span className={styles.sectionTag}>{ex.spreadOf ? `Readings for ${ex.spreadOf}` : "Side-by-side comparison"}</span>
      <div className={styles.segment} role="group" aria-label="Comparison display" style={{marginLeft: "auto"}}>
        <button type="button" aria-pressed={mode === "table"} onClick={() => setMode("table")}><Table2 size={12} aria-hidden="true"/> Summary</button>
        <button type="button" aria-pressed={mode === "bars"} onClick={() => setMode("bars")}><BarChart3 size={12} aria-hidden="true"/> Scale</button>
      </div>
    </div>

    {mode === "table" ? <>
      <div className={styles.scoreGrid}>
        {items.map(it => {
          const url = safeUrl(it.p.url);
          const q = cleanQuote(it.p.quote);
          const selected = pair.includes(it.thing);
          const showPeriod = Boolean(it.p.label) && !it.thing.includes(it.p.label);
          return <SpotlightCard key={it.thing} className={styles.scoreCard} spotlightColor={it.spotlight}
            style={{"--c": it.color} as React.CSSProperties}>
            <div className={styles.scoreTop}>
              <span className={styles.scoreName} title={it.thing}><i aria-hidden="true"/><span>{it.thing}</span></span>
              {showPeriod && <span className={styles.periodPill}>{it.p.label}</span>}
            </div>
            <div className={styles.scoreValue}>
              <AnimatedFigure value={it.p.y} unit={ex.unit} hasRange={it.p.low !== undefined} fallback={displayPoint(it.p, ex.unit)}/>
            </div>
            {it.p.low !== undefined && <span className={styles.rangeNote}>Reported range</span>}
            {q && <p className={styles.scoreQuote}>“{q}”</p>}
            <div className={styles.scoreFoot}>
              {items.length > 2 && <button type="button" className={styles.comparePick} aria-pressed={selected} onClick={() => toggle(it.thing)}>
                {selected ? "Comparing" : "Compare"}
              </button>}
              {url ? <a href={url} target="_blank" rel="noreferrer">{it.p.source || "Source"} <ArrowUpRight size={11} aria-hidden="true"/></a>
                : it.p.source ? <span>{it.p.source}</span> : null}
            </div>
          </SpotlightCard>;
        })}
        {missingFacts.map(m => <div key={m} className={`${styles.scoreCard} ${styles.scoreMissing}`}>
          <div className={styles.scoreTop}>
            <span className={styles.scoreName}><CircleDashed size={13} aria-hidden="true"/><span>{m}</span></span>
          </div>
          <div className={styles.missingValue}>Not found yet</div>
          <div className={styles.scoreFoot}><span className={styles.missingTag}>Missing evidence</span></div>
        </div>)}
      </div>

      {ex.spreadOf && <p className={styles.hint}>{items.length} readings give {ex.spreadOf} as {fmt(spreadLow, ex.unit)} to {fmt(max, ex.unit)}. These are estimates of one thing, not a trend.</p>}

      <div className={styles.deltaStrip}>
        <div className={styles.versus}>
          <span><i style={{background: a.color}} aria-hidden="true"/>{a.thing}</span><em>vs</em><span><i style={{background: b.color}} aria-hidden="true"/>{b.thing}</span>
          <strong>{!exactCompare ? "Reported range; no exact ratio or gap" : `${ratio(a.p.y, b.p.y)} · gap ${fmt(Math.abs(a.p.y - b.p.y), ex.unit)}`}</strong>
        </div>
        {!ex.spreadOf && exactCompare && a.p.y > 0 && b.p.y > 0 && (() => {
          const total = a.p.y + b.p.y;
          const pctA = (a.p.y / total) * 100;
          const pctB = 100 - pctA;
          return <div className={styles.splitWrap} aria-label={`Proportion split ${pctA.toFixed(1)}% vs ${pctB.toFixed(1)}%`}>
            <div className={styles.splitBar}>
              <div className={styles.splitSeg} style={{width: `${pctA}%`, background: a.color}}/>
              <div className={styles.splitSeg} style={{width: `${pctB}%`, background: b.color}}/>
            </div>
            <div className={styles.splitLabels}>
              <span>{a.thing} <b>{pctA.toFixed(1)}%</b></span>
              <span>{b.thing} <b>{pctB.toFixed(1)}%</b></span>
            </div>
          </div>;
        })()}
      </div>

      <div className={styles.tableWrap}>
        <table className={styles.compTable}>
          <thead><tr><th scope="col">Subject</th><th scope="col">Value</th><th scope="col">Period</th><th scope="col">Source</th></tr></thead>
          <tbody>
            {items.map(it => {
              const url = safeUrl(it.p.url);
              const pct = Math.max(4, Math.min(100, (it.p.y / max) * 100));
              const selected = pair.includes(it.thing);
              return <tr key={it.thing} data-on={selected}>
                <td className={styles.cellName}>
                  <i style={{background: it.color}} aria-hidden="true"/>
                  {items.length > 2
                    ? <button type="button" className={styles.rowPick} aria-pressed={selected} onClick={() => toggle(it.thing)}>{it.thing}</button>
                    : <span>{it.thing}</span>}
                </td>
                <td className={styles.cellVal}>
                  <strong>{displayPoint(it.p, ex.unit)}</strong>
                  <span className={styles.miniTrack}><span className={styles.miniFill} style={{width: `${pct}%`, background: it.color}}/></span>
                </td>
                <td className={styles.cellMuted}>{it.p.label || "—"}</td>
                <td className={styles.cellSource}>{url ? <a href={url} target="_blank" rel="noreferrer">{it.p.source || "Link"} <ArrowUpRight size={11} aria-hidden="true"/></a> : (it.p.source || "—")}</td>
              </tr>;
            })}
            {missingFacts.map(m => <tr key={"m-" + m} className={styles.rowMissing}>
              <td className={styles.cellName}><CircleDashed size={12} aria-hidden="true"/><span>{m}</span></td>
              <td><span className={styles.missingTag}>Not found</span></td>
              <td className={styles.cellMuted}>—</td>
              <td className={styles.cellMuted}>—</td>
            </tr>)}
          </tbody>
        </table>
      </div>
    </> : <>
      <ul className={styles.bars}>
        {items.map((it, n) => <li key={it.thing} data-on={pair.includes(it.thing)}
          style={{"--c": it.color, "--w": `${(it.p.y / max) * 100}%`, animationDelay: `${n * 50}ms`} as React.CSSProperties}>
          <button type="button" className={styles.barBtn} aria-pressed={pair.includes(it.thing)} onClick={() => toggle(it.thing)}>
            <span className={styles.barLabel}>{it.thing}</span>
            <span className={styles.barTrack}><span className={styles.barFill}/>
              {it.p.low !== undefined && <span className={styles.barRange} style={{left: `${(it.p.low / max) * 100}%`, width: `${((it.p.high! - it.p.low) / max) * 100}%`}}/>}</span>
            <b>{displayPoint(it.p, ex.unit)}</b>
          </button>
        </li>)}
      </ul>
      {ex.spreadOf && <p className={styles.hint}>{items.length} readings give {ex.spreadOf} as {fmt(spreadLow, ex.unit)} to {fmt(max, ex.unit)}. These are estimates of one thing, not a trend.</p>}
      <div className={styles.deltaStrip}>
        <div className={styles.versus}>
          <span><i style={{background: a.color}} aria-hidden="true"/>{a.thing}</span><em>vs</em><span><i style={{background: b.color}} aria-hidden="true"/>{b.thing}</span>
          <strong>{!exactCompare ? "Reported range; no exact ratio or gap" : `${ratio(a.p.y, b.p.y)} · gap ${fmt(Math.abs(a.p.y - b.p.y), ex.unit)}`}</strong>
        </div>
      </div>
    </>}

    {items.length > 2 && <p className={styles.hint}>Select any two items to compare head to head.</p>}
    {!!analysis?.findings?.length && <details className={styles.findings}>
      <summary><Sparkles size={12} aria-hidden="true"/> What the numbers say ({analysis.findings.length})</summary>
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
  return ` (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)`;
}
function ratio(a: number, b: number) {
  const [hi, lo] = a >= b ? [a, b] : [b, a];
  if (!lo || lo <= 0 || hi <= 0) return "difference";
  const r = hi / lo;
  return r >= 1.95 ? `${r.toFixed(2)}× as much` : `${((hi - lo) / lo * 100).toFixed(1)}% higher`;
}
function retarget(question: string, x: number) {
  return /\b(1[89]\d\d|20\d\d)\b/.test(question) ? question.replace(/\b(1[89]\d\d|20\d\d)\b/, String(Math.floor(x))) : `${question} (${Math.floor(x)})`;
}
