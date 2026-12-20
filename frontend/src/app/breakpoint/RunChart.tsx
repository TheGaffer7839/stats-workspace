"use client";
import {Component, useState} from "react";
import Butterfly, {type ButterflyRow} from "../compare/Butterfly";
import styles from "./runChart.module.css";

type Line = {kind: "line"; x: number[]; y: number[]; fit?: number[] | null; start?: [number, number]; end?: [number, number];
  rate?: number | null; break?: number; levels?: {before: number; after: number}};
type Box = {kind: "box"; groups: Record<string, number[]>; ci?: Record<string, [number, number, number]>};
type Scatter = {kind: "scatter"; x: number[]; y: number[]; fit?: [number, number]; xlabel?: string; ylabel?: string};
type Stacked = {kind: "stacked"; rows: string[]; cols: string[]; values: number[][]; ci?: [number, number][]};
type Bars = {kind: "bars"; labels: string[]; values: number[]; expected?: number[]};
type Hist = {kind: "histogram"; values: number[]; bins?: [number, number, number][]; median?: number};
type Share = {kind: "share"; share: number; low: number; high: number; agree: number; n: number};
type Paired = {kind: "butterfly"; things: [string, string]; rows: (ButterflyRow & {gap_pct?: number | null})[];
  bases?: {name: string; rows: ButterflyRow[]}[]; score?: Record<string, number>};
export type RunChartData = {kind: "sample"; count: number; minimum: number} | Line | Box | Scatter | Stacked | Bars | Hist | Share | Paired;

export const fmt = (v: number) => !Number.isFinite(v) ? "—" : Math.abs(v) >= 1e4 ? Math.round(v).toLocaleString()
  : Math.abs(v) >= 100 ? (+v.toFixed(1)).toLocaleString() : (+v.toPrecision(3)).toString();
const year = (v: number) => Math.abs(v - Math.round(v)) < .05 ? String(Math.round(v)) : v.toFixed(1);
const W = 320, H = 150, L = 34, R = 10, T = 14, B = 22;

function scale(lo: number, hi: number, a: number, b: number) {
  const span = hi - lo || Math.abs(hi) || 1;
  return (v: number) => a + (v - lo) / span * (b - a);
}
const pad = (lo: number, hi: number) => { const p = (hi - lo) * .08 || Math.abs(hi) * .1 || 1; return [lo - p, hi + p]; };

function LineChart({c}: {c: Line}) {
  const ys = [...c.y, ...(c.fit ?? []), ...(c.levels ? [c.levels.before, c.levels.after] : [])];
  const [y0, y1] = pad(Math.min(...ys), Math.max(...ys));
  const x = scale(Math.min(...c.x), Math.max(...c.x), L, W - R), y = scale(y0, y1, H - B, T);
  const path = c.x.map((v, i) => `${i ? "L" : "M"}${x(v).toFixed(1)} ${y(c.y[i]).toFixed(1)}`).join("");
  const brk = c.break;
  return <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label="Line over time">
    <line x1={L} x2={W - R} y1={H - B} y2={H - B} className={styles.axis}/>
    <text x={L - 5} y={y(y1) + 8} className={styles.tick} textAnchor="end">{fmt(y1)}</text>
    <text x={L - 5} y={y(y0)} className={styles.tick} textAnchor="end">{fmt(y0)}</text>
    <text x={L} y={H - 6} className={styles.tick}>{year(c.x[0])}</text>
    <text x={W - R} y={H - 6} className={styles.tick} textAnchor="end">{year(c.x.at(-1)!)}</text>
    {brk !== undefined && c.levels && <g className={styles.levels}>
      <line x1={x(brk)} x2={x(brk)} y1={T} y2={H - B} className={styles.split}/>
      <text x={x(brk)} y={T - 3} textAnchor="middle" className={styles.tickHot}>{year(brk)}</text>
      <line x1={L} x2={x(brk)} y1={y(c.levels.before)} y2={y(c.levels.before)} className={styles.level}/>
      <line x1={x(brk)} x2={W - R} y1={y(c.levels.after)} y2={y(c.levels.after)} className={styles.level}/>
      <text x={(L + x(brk)) / 2} y={y(c.levels.before) - 5} textAnchor="middle" className={styles.tickHot}>avg {fmt(c.levels.before)}</text>
      <text x={(x(brk) + W - R) / 2} y={y(c.levels.after) - 5} textAnchor="middle" className={styles.tickHot}>avg {fmt(c.levels.after)}</text>
    </g>}
    {c.fit && <path d={c.x.map((v, i) => `${i ? "L" : "M"}${x(v).toFixed(1)} ${y(c.fit![i]).toFixed(1)}`).join("")} className={styles.fit}/>}
    <path d={path} className={styles.line} pathLength={1}/>
    {c.x.map((v, i) => <circle key={i} cx={x(v)} cy={y(c.y[i])} r={2.2} className={styles.pt}><title>{year(v)}: {fmt(c.y[i])}</title></circle>)}
    {c.start && <g><circle cx={x(c.start[0])} cy={y(c.start[1])} r={4.5} className={styles.mark}/>
      <text x={x(c.start[0]) + 7} y={y(c.start[1]) - 7} className={styles.label}>{fmt(c.start[1])}</text></g>}
    {c.end && <g><circle cx={x(c.end[0])} cy={y(c.end[1])} r={4.5} className={styles.mark}/>
      <text x={x(c.end[0]) - 7} y={y(c.end[1]) - 7} textAnchor="end" className={styles.label}>{fmt(c.end[1])}</text></g>}
  </svg>;
}

function Groups({c}: {c: Box}) {
  const names = Object.keys(c.groups).slice(0, 10);
  const all = names.flatMap(n => [...c.groups[n], ...(c.ci?.[n]?.slice(1) ?? [])]);
  const [lo, hi] = pad(Math.min(...all), Math.max(...all));
  const x = scale(lo, hi, 0, 100);
  return <div className={styles.groups}>
    {names.map((n, i) => {
      const [m, a, b] = c.ci?.[n] ?? [c.groups[n].reduce((s, v) => s + v, 0) / c.groups[n].length, NaN, NaN];
      return <div key={n} className={styles.group} style={{"--i": i} as React.CSSProperties}>
        <span className={styles.gname} title={n}>{n}</span>
        <span className={styles.track}>
          {c.groups[n].slice(0, 200).map((v, j) => <i key={j} className={styles.dot} style={{left: x(v) + "%", top: 50 + ((j * 37) % 11 - 5) * 3 + "%"}}/>)}
          {Number.isFinite(a) && <em className={styles.ci} style={{left: x(a) + "%", width: x(b) - x(a) + "%"}}/>}
          <b className={styles.mean} style={{left: x(m) + "%"}}/>
        </span>
        <span className={styles.gval}>{fmt(m)}{Number.isFinite(a) && a !== b ? <small> {fmt(a)}–{fmt(b)}</small> : null}</span>
      </div>;
    })}
    <p className={styles.key}><b className={styles.keyMean}/> average <em className={styles.keyCi}/> 95% interval <i className={styles.keyDot}/> each value</p>
  </div>;
}

function ScatterChart({c}: {c: Scatter}) {
  const [x0, x1] = pad(Math.min(...c.x), Math.max(...c.x)), [y0, y1] = pad(Math.min(...c.y), Math.max(...c.y));
  const x = scale(x0, x1, L, W - R), y = scale(y0, y1, H - B, T);
  return <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label={`${c.ylabel ?? "y"} against ${c.xlabel ?? "x"}`}>
    <line x1={L} x2={W - R} y1={H - B} y2={H - B} className={styles.axis}/><line x1={L} x2={L} y1={T} y2={H - B} className={styles.axis}/>
    <text x={L - 5} y={y(y1) + 8} className={styles.tick} textAnchor="end">{fmt(y1)}</text>
    <text x={L - 5} y={y(y0)} className={styles.tick} textAnchor="end">{fmt(y0)}</text>
    <text x={L} y={H - 6} className={styles.tick}>{fmt(x0)}</text><text x={W - R} y={H - 6} className={styles.tick} textAnchor="end">{fmt(x1)}</text>
    {c.fit && <line x1={x(x0)} x2={x(x1)} y1={y(c.fit[0] + c.fit[1] * x0)} y2={y(c.fit[0] + c.fit[1] * x1)} className={styles.fitSolid}/>}
    {c.x.slice(0, 500).map((v, i) => <circle key={i} cx={x(v)} cy={y(c.y[i])} r={3} className={styles.pt}/>)}
    {c.xlabel && <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" className={styles.tick}>{c.xlabel.slice(0, 40)}</text>}
  </svg>;
}

function StackedChart({c}: {c: Stacked}) {
  return <div className={styles.stacks}>
    {c.rows.slice(0, 10).map((r, i) => <div key={r + i} className={styles.stackRow} style={{"--i": i} as React.CSSProperties}>
      <span className={styles.gname} title={r}>{r}</span>
      <span className={styles.stack}>
        {c.cols.map((k, j) => <i key={k} data-j={j % 4} style={{width: c.values[i][j] + "%"}} title={`${k}: ${fmt(c.values[i][j])}%`}>{c.values[i][j] >= 14 ? fmt(c.values[i][j]) + "%" : ""}</i>)}
        {c.ci?.[i] && <em className={styles.stackCi} style={{left: c.ci[i][0] + "%", width: c.ci[i][1] - c.ci[i][0] + "%"}} title="95% interval for the first share"/>}
      </span>
    </div>)}
    <p className={styles.key}>{c.cols.slice(0, 4).map((k, j) => <span key={k}><i className={styles.swatch} data-j={j}/>{k}</span>)}<span><em className={styles.keyCi}/> 95% interval</span></p>
  </div>;
}

function ShareChart({c}: {c: Share}) {
  return <div className={styles.share}>
    <div className={styles.shareTop}><b>{fmt(c.share)}%</b><span>{c.agree} of {c.n}</span></div>
    <span className={styles.stack}>
      <i data-j={0} style={{width: c.share + "%"}}/><i data-j={3} style={{width: 100 - c.share + "%"}}/>
      <em className={styles.stackCi} style={{left: c.low + "%", width: c.high - c.low + "%"}}/>
      <u className={styles.half} style={{left: "50%"}}/>
    </span>
    <p className={styles.key}><span><em className={styles.keyCi}/> likely true share {fmt(c.low)}–{fmt(c.high)}%</span><span><u className={styles.keyHalf}/> even split</span></p>
  </div>;
}

function Histogram({c}: {c: Hist}) {
  const bins = c.bins ?? [];
  if (!bins.length) return null;
  const top = Math.max(...bins.map(b => b[2])) || 1, lo = bins[0][0], hi = bins.at(-1)![1];
  return <div className={styles.hist}>
    <div className={styles.histBars}>
      {bins.map((b, i) => <i key={i} style={{height: Math.max(2, b[2] / top * 100) + "%", "--i": i} as React.CSSProperties} title={`${fmt(b[0])}–${fmt(b[1])}: ${b[2]}`}/>)}
      {c.median !== undefined && <u className={styles.median} style={{left: (c.median - lo) / (hi - lo || 1) * 100 + "%"}} title={`Middle value ${fmt(c.median)}`}/>}
    </div>
    <div className={styles.histAxis}><span>{fmt(lo)}</span>{c.median !== undefined && <b>middle {fmt(c.median)}</b>}<span>{fmt(hi)}</span></div>
  </div>;
}

function BarsChart({c}: {c: Bars}) {
  const top = Math.max(...c.values, ...(c.expected ?? [])) || 1;
  return <div className={styles.groups}>{c.labels.slice(0, 12).map((l, i) => <div key={l + i} className={styles.group} style={{"--i": i} as React.CSSProperties}>
    <span className={styles.gname} title={l}>{l}</span>
    <span className={styles.track}><i className={styles.bar} style={{width: c.values[i] / top * 100 + "%"}}/>
      {c.expected && <u className={styles.expected} style={{left: c.expected[i] / top * 100 + "%"}}/>}</span>
    <span className={styles.gval}>{fmt(c.values[i])}</span>
  </div>)}{c.expected && <p className={styles.key}><u className={styles.keyHalf}/> expected</p>}</div>;
}

function PairedChart({c}: {c: Paired}) {
  const [basis, setBasis] = useState(-1);
  const rows = basis < 0 ? c.rows : c.bases![basis].rows;
  return <div className={styles.paired}>
    {!!c.bases?.length && <div className={styles.bases} role="group" aria-label="Basis">
      <button type="button" aria-pressed={basis < 0} onClick={() => setBasis(-1)}>As reported</button>
      {c.bases.map((b, i) => <button key={b.name} type="button" aria-pressed={basis === i} onClick={() => setBasis(i)}>{b.name}</button>)}
    </div>}
    <Butterfly things={c.things} rows={rows} basis={basis < 0 ? undefined : c.bases![basis].name}/>
  </div>;
}

function Picture({chart}: {chart: RunChartData}) {
  switch (chart.kind) {
    case "sample": return <label className={styles.sample}>
      <progress value={chart.count} max={chart.minimum}/> {chart.count} of {chart.minimum} needed
    </label>;
    case "line": return chart.x.length >= 2 ? <LineChart c={chart}/> : null;
    case "box": return <Groups c={chart}/>;
    case "scatter": return chart.x.length >= 2 ? <ScatterChart c={chart}/> : null;
    case "stacked": return <StackedChart c={chart}/>;
    case "share": return <ShareChart c={chart}/>;
    case "histogram": return <Histogram c={chart}/>;
    case "bars": return <BarsChart c={chart}/>;
    case "butterfly": return <PairedChart c={chart}/>;
    default: return null;
  }
}

// A picture that cannot be drawn is left out; the sentence stays.
class Boundary extends Component<{children: React.ReactNode}, {failed: boolean}> {
  state = {failed: false};
  static getDerivedStateFromError() { return {failed: true}; }
  render() { return this.state.failed ? null : this.props.children; }
}

/** The picture for one Run the numbers result. */
export default function RunChart({chart}: {chart: RunChartData | null | undefined}) {
  return chart ? <Boundary><Picture chart={chart}/></Boundary> : null;
}
