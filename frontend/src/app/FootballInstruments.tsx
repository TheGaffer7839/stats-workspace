"use client";
import { createContext, useContext } from "react";
import { Layers3, Users } from "lucide-react";
import styles from "./investigation.module.css";
import {
  blend,
  formatCutoff,
  formatPct,
  formatPp,
  gridPoint,
  tierMix,
  weightLabel,
  type FootballEvidence,
  type FootballSide,
  type ThresholdPoint,
} from "./football-math";

export type FootballState = {
  data: FootballEvidence;
  threshold: number;
  weight: number;
  changeThreshold: (value: number) => void;
  changeWeight: (value: number) => void;
};
export const FootballContext = createContext<FootballState | null>(null);

function useFootball(): FootballState {
  const value = useContext(FootballContext);
  if (!value) throw Error("Football evidence is unavailable");
  return value;
}

const ABOVE = "var(--bp-accent)";
const RAW = "#98a2b3";
const TIER_COLORS = ["var(--bp-accent)", "var(--bp-bright)", "#f2b279"];

export function FootballVerdictView() {
  const { data, threshold, weight } = useFootball();
  const point = gridPoint(data.grid, threshold);
  const view = blend(point, weight);
  const mode = view.weight === 0 ? "As played" : view.weight === 1 ? "Tier-adjusted" : `${weightLabel(view.weight)} tier-adjusted`;
  const headline = view.leader === "above" ? "Higher pass share leads" : view.leader === "below" ? "Lower pass share leads" : "Win rates are tied";
  return <section className={styles.verdict} aria-live="polite">
    <div className={styles.cardHeader}><span className={styles.eyebrow}>Current answer</span><span className={styles.mode}>{mode}</span></div>
    <h2>{headline}</h2>
    <p>Win rate · completed-pass share cutoff {formatCutoff(point.threshold)}</p>
    <div className={styles.scoreList}>
      <div className={styles.score}>
        <span><i style={{ background: "var(--bp-edge)" }} /><b>≥ {formatCutoff(point.threshold)} pass share<small>{point.above.n} team-matches</small></b></span>
        <strong>{formatPct(view.above)}</strong>
      </div>
      <div className={styles.score}>
        <span><i style={{ background: "var(--warn)" }} /><b>&lt; {formatCutoff(point.threshold)} pass share<small>{point.below.n} team-matches</small></b></span>
        <strong>{formatPct(view.below)}</strong>
      </div>
    </div>
    <div className={styles.verdictFoot}><span>Win-rate gap · above minus below</span><strong>{formatPp(view.gap)}</strong></div>
  </section>;
}

function gapTicks(limit: number) {
  return [limit, limit / 2, 0, -limit / 2, -limit];
}
function cutoffTicks(min: number, max: number) {
  const ticks: number[] = [];
  for (let value = Math.ceil(min / 5) * 5; value <= Math.floor(max / 5) * 5; value += 5) ticks.push(value);
  if (ticks[0] !== min) ticks.unshift(min);
  if (ticks[ticks.length - 1] !== max) ticks.push(max);
  return ticks;
}

export function CutoffCurveView() {
  const { data, threshold, weight, changeThreshold } = useFootball();
  const grid = data.grid;
  const point = gridPoint(grid, threshold);
  const view = blend(point, weight);
  const W = 900, H = 232, L = 54, R = 874, T = 18, B = 180;
  const gaps = grid.points.flatMap(p => [p.raw_gap, p.equal?.gap ?? p.raw_gap]);
  const limit = Math.ceil(Math.max(...gaps.map(Math.abs), 0.01) * 100 * 1.12) / 100;
  const x = (value: number) => L + (value - grid.min) / (grid.max - grid.min) * (R - L);
  const y = (value: number) => T + (limit - value) / (2 * limit) * (B - T);
  const path = (pick: (p: ThresholdPoint) => number) => grid.points.map((p, i) =>
    `${i ? "L" : "M"}${x(p.threshold).toFixed(2)} ${y(pick(p)).toFixed(2)}`).join(" ");
  const equalGap = (p: ThresholdPoint) => p.equal?.gap ?? p.raw_gap;
  const xTicks = cutoffTicks(grid.min, grid.max);
  const tickPct = (value: number) => { const scaled = value * 100; return (Math.abs(scaled) < 1e-9 ? "0" : (scaled > 0 ? "+" : "−") + Math.abs(scaled).toFixed(1)) + "pp"; };
  return <section className={styles.weight}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Sensitivity</span><h2>Where do you draw the line?</h2></div><span className={styles.number}>{formatCutoff(point.threshold)}</span></div>
    <p>A team is above the line at or above this share of completed passes (a possession proxy). The gap is the above-cutoff win rate minus the below-cutoff win rate.</p>
    <div className={styles.legend}>
      <span><i style={{ background: RAW }} />Raw gap</span>
      <span><i style={{ background: ABOVE }} />Tier-adjusted gap</span>
      <span><i style={{ background: "var(--bp-accent)" }} />Your setting · {weightLabel(view.weight)}</span>
    </div>
    <span className={styles.swipeHint}>Swipe the chart sideways to see the full 40–64% cutoff range</span>
    <svg className={styles.wideChart} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Win-rate gap from ${formatCutoff(grid.min)} to ${formatCutoff(grid.max)} completed-pass share. At cutoff ${formatCutoff(point.threshold)}, the raw gap is ${formatPp(point.raw_gap, 2)} and the tier-adjusted gap is ${formatPp(equalGap(point), 2)}.`}>
      {gapTicks(limit).map(value => <g key={value}>
        <path d={`M${L} ${y(value)}H${R}`} stroke={Math.abs(value) < 1e-12 ? "#c8cedb" : "#eef0f5"} strokeDasharray={Math.abs(value) < 1e-12 ? "4 4" : undefined} />
        <text x={L - 8} y={y(value) + 3.5} textAnchor="end" fontSize="11" fill="var(--bp-muted)">{tickPct(value)}</text>
      </g>)}
      {xTicks.map(value => <g key={value}>
        <path d={`M${x(value)} ${T}V${B}`} stroke="var(--bp-edge)" />
        <text x={x(value)} y={B + 19} textAnchor="middle" fontSize="11" fill="var(--bp-muted)">{value.toFixed(0)}%</text>
      </g>)}
      <path d={path(p => p.raw_gap)} fill="none" stroke={RAW} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      <path d={path(equalGap)} fill="none" stroke={ABOVE} strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
      <path d={`M${x(point.threshold)} ${T}V${B}`} stroke="var(--bp-ink)" strokeWidth="1.2" opacity=".32" />
      <circle cx={x(point.threshold)} cy={y(point.raw_gap)} r="3.6" fill="var(--bp-panel)" stroke={RAW} strokeWidth="2" />
      <circle cx={x(point.threshold)} cy={y(equalGap(point))} r="3.8" fill="var(--bp-panel)" stroke={ABOVE} strokeWidth="2.2" />
      <circle cx={x(point.threshold)} cy={y(view.gap)} r="5.4" fill="var(--bp-accent)" stroke="var(--bp-edge)" strokeWidth="2" />
    </svg>
    <label className={styles.rangeLabel}>Completed-pass-share cutoff
      <input aria-label="Completed-pass-share cutoff" type="range" min={grid.min} max={grid.max} step={grid.step} value={point.threshold} onChange={e => changeThreshold(e.target.valueAsNumber)} />
    </label>
    <div className={styles.presets}>
      {[40, 50, 60].map(value => <button key={value} className={Math.abs(point.threshold - value) < 1e-9 ? styles.selected : ""} onClick={() => changeThreshold(value)}>{value}%{value === 50 ? " majority" : ""}</button>)}
    </div>
  </section>;
}

export function AdjustmentControlView() {
  const { data, threshold, weight, changeWeight } = useFootball();
  const point = gridPoint(data.grid, threshold);
  const view = blend(point, weight);
  const equal = point.equal ?? { above: point.above.rate, below: point.below.rate, gap: point.raw_gap };
  const lowest = Math.min(point.above.rate, point.below.rate, equal.above, equal.below);
  const highest = Math.max(point.above.rate, point.below.rate, equal.above, equal.below);
  const pad = Math.max((highest - lowest) * 0.25, 0.015);
  const low = lowest - pad, high = highest + pad, span = high - low;
  const x = (value: number) => 59 + 416 * value;
  const y = (value: number) => 144 - 118 * (value - low) / span;
  const ticks = Array.from({ length: 5 }, (_, i) => low + span * i / 4);
  const crossing = point.crossing_weight;
  const equalGap = equal.gap;
  return <section className={styles.weight}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Sensitivity</span><h2>Reweight opponent strength</h2></div><span className={styles.number}>{weightLabel(view.weight)}</span></div>
    <p>0% uses every team-match as played. 100% gives each opponent tier equal weight (Top 6, Middle 8, Bottom 6).</p>
    <div className={styles.legend}>
      <span><i style={{ background: "var(--bp-accent)" }} />≥ {formatCutoff(point.threshold)} pass share</span>
      <span><i style={{ background: "var(--warn)" }} />&lt; {formatCutoff(point.threshold)} pass share</span>
    </div>
    <svg className={styles.chart} viewBox="0 0 500 190" role="img" aria-label="Win rates above and below the cutoff as the opponent-tier adjustment moves from matches as played to equal tier weights.">
      {ticks.map((value, i) => <g key={i}>
        <text x="48" y={y(value) + 4} textAnchor="end" fill="var(--bp-muted)" fontSize="10">{formatPct(value)}</text>
        <path d={`M59 ${y(value)}H475`} stroke="var(--bp-edge)" />
      </g>)}
      {crossing !== null && <g>
        <path d={`M${x(crossing)} 17V151`} stroke="var(--bp-edge)" strokeDasharray="4 4" />
        <text x={Math.min(448, x(crossing) + 7)} y="13" fontSize="10" fill="var(--bp-muted)">Tie</text>
      </g>}
      <path d={`M${x(view.weight)} 19V151`} stroke="var(--bp-ink)" opacity=".45" />
      <g stroke="var(--warn)" strokeWidth="3.2" strokeLinecap="round" fill="none">
        <path d={`M59 ${y(point.below.rate)} L475 ${y(equal.below)}`} />
      </g>
      <g stroke="var(--bp-accent)" strokeWidth="3.2" strokeLinecap="round" fill="none">
        <path d={`M59 ${y(point.above.rate)} L475 ${y(equal.above)}`} />
      </g>
      <circle cx={x(view.weight)} cy={y(view.above)} r="5.6" fill="var(--bp-panel)" stroke="var(--bp-accent)" strokeWidth="3.2" />
      <circle cx={x(view.weight)} cy={y(view.below)} r="5.6" fill="var(--bp-panel)" stroke="var(--warn)" strokeWidth="3.2" />
      <text x="59" y="173" fontSize="11" fill="var(--bp-muted)">As played</text>
      <text x="475" y="173" fontSize="11" textAnchor="end" fill="var(--bp-muted)">Equal opponent tiers</text>
    </svg>
    <label className={styles.rangeLabel}>Adjustment toward equal opponent tiers
      <input aria-label="Opponent-tier adjustment" type="range" min="0" max="1" step="0.001" value={view.weight} onChange={e => changeWeight(e.target.valueAsNumber)} />
    </label>
    <div className={styles.presets}>
      <button className={view.weight === 0 ? styles.selected : ""} onClick={() => changeWeight(0)}>As played</button>
      {crossing !== null && <button className={Math.abs(view.weight - crossing) < 1e-9 ? styles.selected : styles.tie} onClick={() => changeWeight(crossing)}>Tie at {weightLabel(crossing)}</button>}
      <button className={view.weight === 1 ? styles.selected : ""} onClick={() => changeWeight(1)}>Equal tiers</button>
    </div>
    {crossing === null && <p>At this cutoff the same side leads with and without tier adjustment ({formatPp(equalGap)} when adjusted).</p>}
  </section>;
}

export function TierTableView() {
  const { data, threshold } = useFootball();
  const point = gridPoint(data.grid, threshold);
  const equal = point.equal;
  const cutoff = formatCutoff(point.threshold);
  const ranks = (id: number) => data.tiers.find(tier => tier.id === id)?.ranks ?? "";
  return <section className={styles.records}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Breakdown</span><h2>Split by opponent strength</h2></div><Layers3 size={20} /></div>
    <p>Win rate above and below the {cutoff} cutoff inside each opponent tier, grouped by the opponent&apos;s final 2015/16 table rank.</p>
    <table>
      <thead><tr><th>Opponent tier</th><th>≥ {cutoff} win rate</th><th>&lt; {cutoff} win rate</th><th>Gap</th></tr></thead>
      <tbody>
        {point.tiers.map(tier => <tr key={tier.id}>
          <th>{tier.label}<small>Ranks {ranks(tier.id)}</small></th>
          <td><strong>{formatPct(tier.above.rate)}</strong><small>{tier.above.wins} of {tier.above.n} wins</small></td>
          <td><strong>{formatPct(tier.below.rate)}</strong><small>{tier.below.wins} of {tier.below.n} wins</small></td>
          <td><strong>{formatPp(tier.gap)}</strong><small>above minus below</small></td>
        </tr>)}
        {equal && <tr className={styles.summaryRow}>
          <th>Equal tier average<small>Each tier weighted 1/3</small></th>
          <td><strong>{formatPct(equal.above)}</strong><small>average of tier rates</small></td>
          <td><strong>{formatPct(equal.below)}</strong><small>average of tier rates</small></td>
          <td><strong>{formatPp(equal.gap)}</strong><small>above minus below</small></td>
        </tr>}
        <tr className={styles.summaryRow}>
          <th>All matches (raw)<small>Pooled as played</small></th>
          <td><strong>{formatPct(point.above.rate)}</strong><small>{point.above.wins} of {point.above.n} wins</small></td>
          <td><strong>{formatPct(point.below.rate)}</strong><small>{point.below.wins} of {point.below.n} wins</small></td>
          <td><strong>{formatPp(point.raw_gap)}</strong><small>above minus below</small></td>
        </tr>
      </tbody>
    </table>
    <p className={styles.tableNote}>Win = goals for &gt; goals against (draws are not wins). A tier is the opponent&apos;s final league-table group; it is a season-long summary, not an independent pre-match rating.</p>
  </section>;
}

export function OpponentMixView() {
  const { data, threshold } = useFootball();
  const point = gridPoint(data.grid, threshold);
  const cutoff = formatCutoff(point.threshold);
  const rows: [FootballSide, string][] = [["above", `≥ ${cutoff} pass share`], ["below", `< ${cutoff} pass share`]];
  const bottom = point.tiers.find(tier => tier.id === 2);
  const aboveBottom = bottom ? bottom.above.n / point.above.n : 0;
  const belowBottom = bottom ? bottom.below.n / point.below.n : 0;
  const contrast = aboveBottom > belowBottom ? "more often" : belowBottom > aboveBottom ? "less often" : "just as often";
  return <section className={styles.exposure}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Mechanism</span><h2>Who are high-possession teams playing?</h2></div><Users size={20} /></div>
    <p>Each bar splits all team-matches in one group by opponent tier. At this cutoff, Bottom 6 opponents make up {formatPct(aboveBottom)} of the ≥ group versus {formatPct(belowBottom)} of the &lt; group — the above group faces weaker opponents {contrast}, so the raw comparison mixes possession with opponent strength.</p>
    {rows.map(([side, label]) => {
      const mix = tierMix(point, side);
      return <div className={styles.mixRow} key={side}>
        <strong>{label}<small>{point[side].n} team-matches</small></strong>
        <div className={styles.mixBar} role="img" aria-label={`${label} opponent mix: ` + mix.map(t => `${t.label} ${formatPct(t.share)}`).join(", ")}>
          {mix.map(tier => <span key={tier.id} style={{ width: (100 * tier.share).toFixed(2) + "%", background: TIER_COLORS[tier.id] }} title={`${tier.label}: ${formatPct(tier.share)} (${tier.n})`} />)}
        </div>
        <ul>{mix.map(tier => <li key={tier.id}><span style={{ background: TIER_COLORS[tier.id] }} />{tier.label} · {formatPct(tier.share)} <small>({tier.n})</small></li>)}</ul>
      </div>;
    })}
  </section>;
}
