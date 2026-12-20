"use client";

import {PickMark} from "@/app/brain/PickMark";
import { useContext, useEffect, useMemo, useState } from "react";
import { BarChart3, CalendarClock, LoaderCircle, Swords, Trophy, Zap } from "lucide-react";
import {
  getView,
  type LeaderboardData,
  type ViewData,
  type ViewKind,
} from "@/lib/advanced";
import styles from "./advanced.module.css";

// ---------------------------------------------------------------------------
// One default view per data shape. Every number arrives computed by the
// server (/datasets/{id}/view); these components only draw it.
// ---------------------------------------------------------------------------

const TITLES: Record<ViewKind, { title: string; icon: typeof Trophy }> = {
  line: { title: "Over time", icon: CalendarClock },
  head_to_head: { title: "Head to head", icon: Swords },
  bars: { title: "Counts by category", icon: BarChart3 },
  leaderboard: { title: "Leaderboard", icon: Trophy },
  events: { title: "How often, and when", icon: Zap },
};

/** Animate from zero once mounted (a frame later, so the transition runs). */
function useGrown() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setOn(true));
    return () => cancelAnimationFrame(id);
  }, []);
  return on;
}

const fmt = (x: number | null | undefined, digits = 3) =>
  x == null || !Number.isFinite(x) ? "—" : Math.abs(x) >= 1000 ? x.toLocaleString("en-US", { maximumFractionDigits: 0 }) : Number(x.toPrecision(digits)).toString();
const pct = (x: number | null | undefined, digits = 1) => (x == null ? "—" : (x * 100).toFixed(digits) + "%");
const signed = (x: number) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(2) + "%";
const human = (s: string) => s.replace(/_/g, " ");

function Frame({ kind, summary, children, lab }: { kind: ViewKind; summary?: string; children: React.ReactNode; lab?: boolean }) {
  const { title, icon: Icon } = TITLES[kind];
  return (
    <section className={[styles.root, lab ? styles.lab : ""].join(" ")} aria-label={title} data-view={kind}>
      <div className={styles.viewCard}>
        <div className={styles.eyebrow}><Icon size={13} /> {title}</div>
        {summary && <p className={styles.sub}>{summary}</p>}
        {children}
      </div>
    </section>
  );
}

// --- over time → line ------------------------------------------------------

export function LineView({ data, lab }: { data: Extract<ViewData, { view: "line" }>; lab?: boolean }) {
  const W = 640, H = 210, L = 46, R = 12, T = 12, B = 30;
  const choose = useContext(PickMark);
  const [point, select] = useState("");
  const pts = data.points;
  const ys = pts.map((p) => p.y);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  if (hi === lo) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.08;
  lo -= pad; hi += pad;
  const x = (i: number) => L + (pts.length === 1 ? (W - L - R) / 2 : (i / (pts.length - 1)) * (W - L - R));
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`).join(" ");
  const area = `${path} L${x(pts.length - 1).toFixed(1)},${H - B} L${x(0).toFixed(1)},${H - B} Z`;
  const every = Math.max(1, Math.ceil(pts.length / 6));
  const gid = "g" + data.dataset_id.slice(0, 8);
  return (
    <Frame kind="line" summary={data.summary} lab={lab}>
      <div className={styles.chartBox}>
        <div className={styles.chartTitle}>{human(data.y)}{data.unit ? ` (${data.unit})` : ""} by {human(data.x)}{data.aggregated ? " · average where several rows share a time" : ""}</div>
        <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label={`${human(data.y)} over ${human(data.x)}`}>
          <defs>
            <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="var(--accent)" stopOpacity=".22" />
              <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
            </linearGradient>
          </defs>
          <line className={styles.axis} x1={L} x2={W - R} y1={H - B} y2={H - B} />
          <text x={L - 6} y={y(hi - pad) + 4} textAnchor="end">{fmt(hi - pad)}</text>
          <text x={L - 6} y={y(lo + pad) + 4} textAnchor="end">{fmt(lo + pad)}</text>
          <path d={area} fill={`url(#${gid})`} className={styles.areaFade} />
          <path d={path} className={styles.drawLine} pathLength={1} />
          {pts.length <= 60 && pts.map((p, i) => (
            <circle key={p.t} cx={x(i)} cy={y(p.y)} r={point === p.t ? 7 : 3.4} onClick={() => {select(p.t);choose(p.t);}}
              className={styles.linePoint} style={{ cursor:"pointer", animationDelay: `${0.25 + i * 0.03}s` }}>
              <title>{`${p.t}: ${p.y}${p.n > 1 ? ` (mean of ${p.n})` : ""}`}</title>
            </circle>
          ))}
          {pts.map((p, i) => (i === 0 || i === pts.length - 1 || (i % every === 0 && i <= pts.length - 1 - every)) && (
            <text key={"x" + p.t} x={x(i)} y={H - 10} textAnchor={i===0?"start":i===pts.length-1?"end":"middle"}>{p.t.length > 10 ? p.t.slice(0, 10) : p.t}</text>
          ))}
        </svg>
      </div>
    </Frame>
  );
}

// --- entities → head to head -------------------------------------------------

export function HeadToHeadView({ data, lab }: { data: Extract<ViewData, { view: "head_to_head" }>; lab?: boolean }) {
  const grown = useGrown();
  return (
    <Frame kind="head_to_head" summary={data.summary} lab={lab}>
      <div className={styles.h2hHead}>
        <span />
        {data.entities.map((e, i) => <span key={e} className={styles.h2hName} data-side={i}>{e}</span>)}
      </div>
      <div className={styles.h2hRows}>
        {data.rows.map((row) => {
          const max = Math.max(...row.sides.map((s) => Math.abs(s.mean ?? 0)), 1e-12);
          return (
            <div key={row.measure} className={styles.h2hRow}>
              <div className={styles.h2hLabel}>{row.label}{row.unit ? <small> · {row.unit}</small> : null}</div>
              {row.sides.map((s, i) => (
                <div key={s.label} className={styles.h2hSide} data-lead={row.higher === s.label || undefined}>
                  <div className={styles.track}>
                    <div className={[styles.fill, i % 2 ? styles.fillAlt : ""].join(" ")}
                         style={{ width: grown && s.mean != null ? `${(Math.abs(s.mean) / max) * 100}%` : 0 }} />
                  </div>
                  <span className={styles.h2hValue}>{s.display ?? fmt(s.mean, 4)}{s.n > 1 && <small> n={s.n}</small>}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </Frame>
  );
}

// --- counts → bars ------------------------------------------------------------

export function CountBarsView({ data, lab }: { data: Extract<ViewData, { view: "bars" }>; lab?: boolean }) {
  const grown = useGrown();
  const max = Math.max(...data.bars.map((b) => b.count), 1e-12);
  return (
    <Frame kind="bars" summary={data.summary} lab={lab}>
      <div className={styles.chartBox}>
        <div className={styles.chartTitle}>{data.measure === "rows" ? "Rows" : human(data.measure)} per {human(data.category)}</div>
        <div className={styles.bars}>
          {data.bars.map((b, i) => (
            <div key={b.label} className={styles.barRow} style={{ animationDelay: `${i * 0.03}s` }}>
              <span className={styles.barLabel}>{b.label}</span>
              <div className={styles.track}><div className={styles.fill} style={{ width: grown ? `${(b.count / max) * 100}%` : 0 }} /></div>
              <span className={styles.barValue}>{fmt(b.count, 4)}</span>
            </div>
          ))}
        </div>
        {data.hidden > 0 && <p className={styles.sub}>{data.hidden} smaller categories not shown.</p>}
      </div>
    </Frame>
  );
}

// --- rankings → leaderboard -------------------------------------------------

export function LeaderboardView({ data, lab, summary }: { data: Omit<LeaderboardData, "view">; lab?: boolean; summary?: string }) {
  const [win, setWin] = useState(data.window ?? data.windows[0]);
  const [all, setAll] = useState(false);
  const grown = useGrown();
  const rows = useMemo(() => data.rows[win] ?? [], [data.rows, win]);
  const max = Math.max(...rows.map((r) => Math.abs(r.change_pct)), 0.01);
  const maxVol = Math.max(...rows.map((r) => r.volatility_pct ?? 0), 0.01);
  const shown = all ? rows : rows.slice(0, 5).concat(rows.length > 8 ? rows.slice(-3) : rows.slice(5));
  const first = rows[0];
  return (
    <Frame kind="leaderboard" summary={summary} lab={lab}>
      <div className={styles.adjust} role="group" aria-label="Adjust the window">
        <span className={styles.adjustLabel}>Adjust · window</span>
        <div className={styles.segment}>
          {data.windows.map((w) => (
            <button key={w} type="button" aria-pressed={w === win} className={w === win ? styles.segOn : styles.segOff} onClick={() => setWin(w)}>{w}</button>
          ))}
        </div>
        <span className={styles.adjustNote}>vs {data.base_name} ({data.base})</span>
      </div>
      <div className={styles.board} key={win}>
        <div className={styles.boardHead}><span>#</span><span>Currency</span><span>Change in value</span><span>Volatility</span></div>
        {shown.map((r, i) => (
          <div key={r.currency} className={styles.boardRow} style={{ animationDelay: `${i * 0.035}s` }} data-gap={!all && rows.length > 8 && i === 5 || undefined}>
            <span className={styles.rank}>{r.rank}</span>
            <span className={styles.who}><b>{r.currency}</b> <small>{r.name}</small>{r.pegged && <em className={styles.smallTag}>pegged</em>}</span>
            <span className={styles.diverge}>
              <span className={styles.zero} />
              <span className={r.change_pct >= 0 ? styles.gain : styles.loss}
                    style={{ width: grown ? `${(Math.abs(r.change_pct) / max) * 50}%` : 0 }} />
              <b className={r.change_pct >= 0 ? styles.gainText : styles.lossText}>{signed(r.change_pct)}</b>
            </span>
            <span className={styles.vol} title="Annualized volatility of daily moves">
              <span className={styles.volTrack}><span className={styles.volFill} style={{ width: grown ? `${((r.volatility_pct ?? 0) / maxVol) * 100}%` : 0 }} /></span>
              {r.volatility_pct == null ? "—" : r.volatility_pct.toFixed(1) + "%"}
            </span>
          </div>
        ))}
      </div>
      {rows.length > 8 && (
        <button type="button" className={styles.ghostBtn} style={{ marginTop: 10 }} onClick={() => setAll((v) => !v)}>
          {all ? "Show top and bottom only" : `Show all ${rows.length} currencies`}
        </button>
      )}
      <p className={styles.fine}>
        Not financial advice. Change = value of one unit in {data.base} at the end of the window vs the start
        {first ? ` (${first.start_date} → ${first.end_date})` : ""}, from ECB reference rates. Volatility = annualized
        standard deviation of daily moves. Past moves do not predict the next one.
      </p>
    </Frame>
  );
}

// --- events → how often + under what conditions --------------------------------

export function EventsView({ data, lab }: { data: Extract<ViewData, { view: "events" }>; lab?: boolean }) {
  const grown = useGrown();
  const dots = Math.min(data.n, 60);
  const hits = data.n ? Math.round((data.k / data.n) * dots) : 0;
  return (
    <Frame kind="events" summary={data.summary} lab={lab}>
      <div className={styles.eventTop}>
        <div>
          <div className={styles.statValue}>{pct(data.rate)}</div>
          <div className={styles.statCi}>{data.k} of {data.n} rows · {data.event}{data.ci ? ` · 95% CI ${pct(data.ci[0], 0)}–${pct(data.ci[1], 0)}` : ""}</div>
        </div>
        <div className={styles.dotGrid} aria-hidden>
          {Array.from({ length: dots }, (_, i) => (
            <i key={i} className={i < hits ? styles.dotHit : undefined} style={{ animationDelay: `${i * 0.012}s` }} />
          ))}
        </div>
      </div>
      {data.conditions.map((c) => (
        <div key={c.column} className={styles.chartBox}>
          <div className={styles.chartTitle}>By {c.label}{c.derived ? " (derived from the date)" : ""}</div>
          <div className={styles.bars}>
            {c.levels.map((lv) => (
              <div key={lv.label} className={styles.barRow}>
                <span className={styles.barLabel}>{lv.label}{lv.small && <em className={styles.smallTag}>small n</em>}</span>
                <div className={styles.track}>
                  <div className={[styles.fill, lv.small ? styles.fillThin : ""].join(" ")} style={{ width: grown && lv.rate != null ? `${lv.rate * 100}%` : 0 }} />
                  {lv.ci && <div className={styles.whisker} style={{ left: `${lv.ci[0] * 100}%`, width: `${(lv.ci[1] - lv.ci[0]) * 100}%` }} />}
                  {data.rate != null && <div className={styles.refLine} style={{ left: `${data.rate * 100}%` }} />}
                </div>
                <span className={styles.barValue}>{pct(lv.rate, 0)} <small>{lv.k}/{lv.n}</small></span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </Frame>
  );
}

// --- dispatcher ----------------------------------------------------------------

export function ShapeView({ data, lab }: { data: ViewData; lab?: boolean }) {
  switch (data.view) {
    case "line": return <LineView data={data} lab={lab} />;
    case "head_to_head": return <HeadToHeadView data={data} lab={lab} />;
    case "bars": return <CountBarsView data={data} lab={lab} />;
    case "leaderboard": return <LeaderboardView data={data} lab={lab} summary={data.summary} />;
    case "events": return <EventsView data={data} lab={lab} />;
    default: return null;
  }
}

/** Fetch the default view for a dataset (or a forced one) and draw it. */
export function DefaultView({ datasetId, question, view, lab }: { datasetId: string; question?: string | null; view?: ViewKind; lab?: boolean }) {
  const [state, setState] = useState<{ key: string; data?: ViewData; failed?: boolean }>({ key: "" });
  const key = JSON.stringify([datasetId, question ?? null, view ?? null]);
  useEffect(() => {
    let active = true;
    getView(datasetId, question, view).then(
      (data) => { if (active) setState({ key, data }); },
      () => { if (active) setState({ key, failed: true }); },
    );
    return () => { active = false; };
  }, [datasetId, question, view, key]);
  if (state.key !== key) {
    return <div className={[styles.root, lab ? styles.lab : ""].join(" ")}><div className={styles.boot}><LoaderCircle size={14} className={styles.spin} /> Drawing the default view…</div></div>;
  }
  if (state.failed || !state.data || state.data.view === "none") return null;
  return <ShapeView data={state.data} lab={lab} />;
}
