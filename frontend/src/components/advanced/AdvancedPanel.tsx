"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  CircleAlert,
  FlaskConical,
  LoaderCircle,
  Play,
  Sparkles,
  Wrench,
} from "lucide-react";
import {
  advanced,
  fmtNum,
  fmtP,
  fmtPct,
  headlineStats,
  num,
  rows,
  stat,
  statLabel,
  type AdvancedSuggestResponse,
  type AdvancedSuggestion,
  type MissingCard,
} from "@/lib/advanced";
import type { Result, Stat } from "@/types/result";
import styles from "./advanced.module.css";

const SMALL_N = 5;

export interface AdvancedPanelProps {
  datasetId: string;
  sessionId: string;
  /** Catalogue entry the rows came from, so schema kinds and sufficiency apply. */
  entryId?: string | null;
  /** The numeric column the answer page is about. */
  numeric?: string | null;
  defaultOpen?: boolean;
  tone?: "source" | "lab";
}

type RunState = { status: "running" } | { status: "done"; result: Result } | { status: "error"; error: string };

/**
 * Advanced mode: every registry method that fits this dataset, phrased as a
 * question, plus honest "what's missing" cards. Methods are chosen by the
 * server's rules and a dry run on the real rows; a click goes through
 * plan → confirm → run, so session integrity (corrections, history) applies.
 */
export function AdvancedPanel({
  datasetId,
  sessionId,
  entryId,
  numeric,
  defaultOpen = false,
  tone = "source",
}: AdvancedPanelProps) {
  const [open, setOpen] = useState(defaultOpen);
  const [data, setData] = useState<AdvancedSuggestResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [threshold, setThreshold] = useState("");
  const [direction, setDirection] = useState<"above" | "below">("above");
  const [runs, setRuns] = useState<Record<string, RunState>>({});
  const [active, setActive] = useState<string | null>(null);

  async function load(next?: { threshold: number; direction: "above" | "below" }) {
    setLoading(true);
    setError(null);
    try {
      const body = await advanced.suggest(datasetId, {
        entry_id: entryId ?? null,
        numeric: numeric ?? null,
        threshold: next?.threshold ?? null,
        direction: next?.direction ?? "above",
      });
      setData(body);
      if (body.threshold) {
        setThreshold(String(body.threshold.value));
        setDirection(body.threshold.direction);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not read this dataset.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open && !data && !loading && !error) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function run(s: AdvancedSuggestion) {
    setActive(s.key);
    if (runs[s.key]?.status === "running") return;
    setRuns((r) => ({ ...r, [s.key]: { status: "running" } }));
    try {
      const result = await advanced.run(datasetId, sessionId, s);
      setRuns((r) => ({ ...r, [s.key]: { status: "done", result } }));
    } catch (e) {
      setRuns((r) => ({
        ...r,
        [s.key]: { status: "error", error: e instanceof Error ? e.message : "The run failed." },
      }));
    }
  }

  function applyThreshold() {
    const value = Number(threshold);
    if (!Number.isFinite(value)) {
      setError("The threshold must be a number.");
      return;
    }
    setRuns({});
    void load({ threshold: value, direction });
  }

  const unit = data?.threshold?.unit ?? null;

  return (
    <section className={`${styles.root} ${tone === "lab" ? styles.lab : ""}`} aria-label="Advanced analysis">
      <button
        type="button"
        className={`${styles.toggle} ${open ? styles.toggleOpen : ""}`}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <FlaskConical size={15} /> Advanced
        <span className={styles.toggleHint}>· every method that fits this data</span>
        <ChevronDown size={15} />
      </button>

      {open && (
        <div className={styles.panel}>
          <div className={styles.eyebrow}>
            <Sparkles size={12} /> Advanced mode
          </div>
          <p className={styles.lead}>Other questions these rows can answer</p>
          <p className={styles.sub}>
            Picked by rules from the column types, then checked by a dry run on
            these exact rows. Nothing below is offered unless it can run.
          </p>

          {loading && (
            <div className={styles.boot} role="status">
              <LoaderCircle size={15} className={styles.spin} /> Reading the columns and checking each method…
            </div>
          )}
          {error && <div className={styles.err}>{error}</div>}

          {data && (
            <>
              <div className={styles.chips} aria-label="Data shape and column types">
                {data.shapes.map((s) => (
                  <span key={s.shape} className={`${styles.chip} ${styles.shape}`} title={s.why}>
                    {s.shape}
                  </span>
                ))}
                {data.columns.map((c) => (
                  <span key={c.name} className={styles.chip} title={c.why}>
                    <b>{c.name}</b> {c.type}{c.derived ? " · " + c.why : ""}
                    {c.unit ? ` · ${c.unit}` : ""}
                  </span>
                ))}
              </div>

              {data.threshold && (
                <div className={styles.thresholdRow}>
                  <label htmlFor={`adv-t-${datasetId}`}>Chance questions use</label>
                  <select
                    aria-label="Direction"
                    value={direction}
                    onChange={(e) => setDirection(e.target.value as "above" | "below")}
                  >
                    <option value="above">above</option>
                    <option value="below">below</option>
                  </select>
                  <input
                    id={`adv-t-${datasetId}`}
                    inputMode="decimal"
                    value={threshold}
                    onChange={(e) => setThreshold(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && applyThreshold()}
                  />
                  <span>{unit ?? ""} in {data.threshold.column}</span>
                  <button type="button" className={styles.ghostBtn} onClick={applyThreshold}>
                    Update
                  </button>
                </div>
              )}

              <div className={styles.sectionTitle}>
                <Play size={12} /> Ask ({data.suggestions.length})
              </div>
              <div className={styles.list}>
                {data.suggestions.map((s, i) => {
                  const state = runs[s.key];
                  return (
                    <div
                      key={s.key}
                      className={`${styles.item} ${active === s.key ? styles.itemActive : ""}`}
                      style={{ animationDelay: `${Math.min(i, 10) * 35}ms` }}
                    >
                      <button
                        type="button"
                        className={styles.ask}
                        onClick={() => void run(s)}
                        aria-expanded={Boolean(state)}
                      >
                        <span className={styles.askIcon}>
                          {state?.status === "running" ? (
                            <LoaderCircle size={14} className={styles.spin} />
                          ) : (
                            <Play size={13} />
                          )}
                        </span>
                        <span className={styles.askText}>
                          <span className={styles.askQ}>{s.question}</span>
                          <span className={styles.askTells}>{s.tells}</span>
                        </span>
                        <span className={styles.askMeta}>
                          <span className={styles.methodTag}>{s.method}</span>
                          {s.caveats.length > 0 && (
                            <span className={styles.caveatDot} title={s.caveats.join(" ")}>
                              <i /> {s.caveats.length} note{s.caveats.length > 1 ? "s" : ""}
                            </span>
                          )}
                        </span>
                      </button>
                      {state?.status === "running" && (
                        <div className={styles.result}>
                          <span className={styles.running}>
                            <LoaderCircle size={13} className={styles.spin} /> planning, confirming, running…
                          </span>
                        </div>
                      )}
                      {state?.status === "error" && (
                        <div className={styles.result}>
                          <div className={styles.err}>{state.error}</div>
                        </div>
                      )}
                      {state?.status === "done" && (
                        <ResultView result={state.result} suggestion={s} unit={unit} />
                      )}
                    </div>
                  );
                })}
              </div>

              {data.missing.length > 0 && (
                <>
                  <div className={styles.sectionTitle}>
                    <Wrench size={12} /> What&apos;s missing ({data.missing.length})
                  </div>
                  <div className={styles.missing}>
                    {data.missing.map((m, i) => (
                      <MissingView key={m.key} card={m} delay={i * 50} />
                    ))}
                  </div>
                </>
              )}

              <p className={styles.fine}>
                Ranked by {data.ranked_by}; no model wrote these questions or
                numbers. Each click creates a one-method plan, confirms it and
                runs it, so it is counted in this session&apos;s multiple-testing
                corrections and run history.
              </p>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function MissingView({ card, delay }: { card: MissingCard; delay: number }) {
  return (
    <div className={styles.missCard} style={{ animationDelay: `${delay}ms` }}>
      <div className={styles.missTitle}>
        <CircleAlert size={14} /> {card.title}
      </div>
      <p className={styles.missText}>{card.missing}</p>
      <p className={styles.missFix}>
        <b>What would fix it:</b> {card.fix}
      </p>
      {card.groups && card.groups.length > 0 && (
        <div className={styles.groupChips}>
          {card.groups.map((g) => (
            <span key={g.label} className={styles.groupChip}>
              {g.label} · n={g.n}
              {g.n < SMALL_N ? " · small" : ""}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

const PCT = /^(probability|p_|model_spread)/;

function StatBox({
  s,
  delay,
  unit,
  result,
}: {
  s: Stat;
  delay: number;
  unit: string | null;
  result?: Result;
}) {
  const pct = PCT.test(s.name);
  const v = num(s.value);
  const show = pct ? fmtPct(v) : fmtNum(v);
  const ci = s.ci
    ? pct
      ? `${fmtPct(s.ci.lower)} – ${fmtPct(s.ci.upper)}`
      : `${fmtNum(s.ci.lower)} – ${fmtNum(s.ci.upper)}`
    : null;
  return (
    <div className={styles.statBox} style={{ animationDelay: `${delay}ms` }}>
      <div className={styles.statName}>{statLabel(s.name, result)}</div>
      <div className={styles.statValue}>
        {show}
        {!pct && s.unit ? <small style={{ fontSize: 12, fontWeight: 500, marginLeft: 5 }}>{s.unit}</small> : null}
        {!pct && !s.unit && unit && /mean|median|^50%|difference|slope|change/.test(s.name) ? (
          <small style={{ fontSize: 12, fontWeight: 500, marginLeft: 5 }}>{unit}</small>
        ) : null}
      </div>
      {ci && (
        <div className={styles.statCi}>
          {Math.round((s.ci?.level ?? 0.95) * 100)}% CI {ci}
        </div>
      )}
    </div>
  );
}

export function ResultView({
  result,
  suggestion,
  unit,
}: {
  result: Result;
  suggestion: AdvancedSuggestion;
  unit: string | null;
}) {
  const failed = result.assumptions.filter((a) => a.passed === false && a.check !== "Eligibility");
  const pill =
    result.status === "blocked"
      ? [styles.pillBlocked, "Blocked"]
      : result.status === "warning"
        ? [styles.pillWarn, "Ran · read the notes"]
        : [styles.pillOk, "Ran cleanly"];
  const heads = headlineStats(result);
  return (
    <div className={styles.result}>
      <div className={styles.statusRow}>
        <span className={`${styles.pill} ${pill[0]}`}>{pill[1]}</span>
        <span>
          {suggestion.derive?.crosstab
            ? `${result.data_issues?.n_used ?? "—"} cells, counted from the stored rows`
            : `n = ${result.data_issues?.n_used ?? "—"}`}
          {result.data_issues?.n_dropped ? ` · ${result.data_issues.n_dropped} incomplete rows dropped` : ""}
        </span>
      </div>
      {result.status === "blocked" ? (
        <ul className={styles.checks}>
          <li>
            <b>What&apos;s missing:</b> {result.error}
          </li>
        </ul>
      ) : (
        <>
          <div className={styles.stats}>
            {heads.map((s, i) => (
              <StatBox key={s.name} s={s} delay={i * 60} unit={unit} result={result} />
            ))}
            {result.effect && !heads.some((h) => h.value === result.effect?.value) && (
              <StatBox
                s={{ name: result.effect.name, value: result.effect.value, ci: result.effect.ci }}
                delay={heads.length * 60}
                unit={null}
              />
            )}
          </div>
          {result.test && (
            <p className={styles.testLine}>
              {fmtP(result.test.p).startsWith("<") ? (
                <>p <b>{fmtP(result.test.p)}</b></>
              ) : (
                <>p = <b>{fmtP(result.test.p)}</b></>
              )}
              {result.test.p_adjusted != null && (
                <>
                  {" "}· adjusted <b>{fmtP(result.test.p_adjusted)}</b> ({result.test.correction})
                </>
              )}
              {result.test.null_hypothesis ? ` · null: ${result.test.null_hypothesis}` : ""}
            </p>
          )}
          <Chart result={result} family={suggestion.family} unit={unit} />
        </>
      )}
      {(failed.length > 0 || suggestion.caveats.length > 0) && (
        <ul className={styles.checks}>
          {failed.map((a) => (
            <li key={a.check}>
              <b>{a.check}.</b> {a.detail}
            </li>
          ))}
          {suggestion.caveats
            .filter((c) => !failed.some((a) => a.detail === c))
            .map((c) => (
              <li key={c}>{c}</li>
            ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Charts — draw the server's numbers; nothing is estimated here.
// ---------------------------------------------------------------------------

function useGrow(): boolean {
  const [grown, setGrown] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setGrown(true));
    return () => cancelAnimationFrame(id);
  }, []);
  return grown;
}

function Chart({ result, family, unit }: { result: Result; family: string; unit: string | null }) {
  const view = result.views[0]?.component ?? "";
  if (view === "probability.threshold") return <ThresholdChart result={result} />;
  if (view === "probability.conditional") return <ConditionalChart result={result} />;
  if (view === "probability.tail") return <TailChart result={result} />;
  if (view === "trend.line") return <TrendChart result={result} unit={unit} />;
  const obs = rows(result, result.views[0]?.data_ref ?? "observations");
  if (obs.length && "values" in obs[0]) return <GroupsChart result={result} unit={unit} />;
  if (obs.length && "count" in obs[0] && "row" in obs[0]) return <CountsChart result={result} />;
  if (obs.length && "x" in obs[0] && "y" in obs[0]) return <ScatterChart result={result} />;
  if (obs.length && "value" in obs[0]) return <StripChart result={result} unit={unit} />;
  void family;
  return null;
}

function Bar({
  label,
  sub,
  value,
  lo,
  hi,
  scale,
  thin,
  refAt,
  text,
}: {
  label: string;
  sub?: string;
  value: number | null;
  lo?: number | null;
  hi?: number | null;
  scale: number;
  thin?: boolean;
  refAt?: number | null;
  text: string;
}) {
  const grown = useGrow();
  const pct = (v: number) => `${Math.max(0, Math.min(100, (v / scale) * 100))}%`;
  return (
    <div className={styles.barRow}>
      <span className={styles.barLabel} title={label}>
        {label}
        {sub ? <small> {sub}</small> : null}
        {thin ? <span className={styles.smallTag}>small n</span> : null}
      </span>
      <span className={styles.track}>
        <span
          className={`${styles.fill} ${thin ? styles.fillThin : ""}`}
          style={{ width: grown && value != null ? pct(value) : 0 }}
        />
        {lo != null && hi != null && (
          <span
            className={styles.whisker}
            style={{ left: grown ? pct(lo) : 0, width: grown ? `calc(${pct(hi)} - ${pct(lo)})` : 0 }}
          />
        )}
        {refAt != null && <span className={styles.refLine} style={{ left: grown ? pct(refAt) : 0 }} />}
      </span>
      <span className={styles.barValue}>{text}</span>
    </div>
  );
}

function ThresholdChart({ result }: { result: Result }) {
  const p = stat(result, "probability");
  const v = num(p?.value);
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>Observed share past the threshold, with its interval</div>
      <div className={styles.bars}>
        <Bar label="All rows" value={v} lo={p?.ci?.lower} hi={p?.ci?.upper} scale={1} text={fmtPct(v)} />
      </div>
      {p?.note && <div className={styles.legend}>{p.note}</div>}
    </div>
  );
}

function ConditionalChart({ result }: { result: Result }) {
  const groups = rows(result, "groups");
  const all = num(stat(result, "probability_all_rows")?.value);
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>Chance within each group (bars), interval (whiskers), all rows (orange line)</div>
      <div className={styles.bars}>
        {groups.map((g) => {
          const n = num(g.n) ?? 0;
          const v = num(g.probability);
          return (
            <Bar
              key={String(g.label)}
              label={String(g.label)}
              sub={`n=${n}`}
              value={v}
              lo={num(g.lower)}
              hi={num(g.upper)}
              scale={1}
              thin={n < SMALL_N}
              refAt={all}
              text={fmtPct(v)}
            />
          );
        })}
      </div>
      {groups.some((g) => (num(g.n) ?? 0) < SMALL_N) && (
        <div className={styles.legend}>
          <span>
            <i style={{ background: "repeating-linear-gradient(135deg,var(--bp-edge) 0 3px,var(--bp-wash) 3px 6px)" }} /> fewer than {SMALL_N} rows: close to a guess
          </span>
        </div>
      )}
    </div>
  );
}

function TailChart({ result }: { result: Result }) {
  const models = rows(result, "models");
  const emp = num(stat(result, "p_empirical")?.value);
  const values = models.map((m) => num(m.probability) ?? 0).concat(emp ?? 0);
  const scale = Math.min(1, Math.max(0.05, ...values) * 1.25);
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>
        Each model&apos;s chance (bars) against the observed share (orange line) · scale 0–{fmtPct(scale)}
      </div>
      <div className={styles.bars}>
        {models.map((m) => {
          const v = num(m.probability);
          return (
            <Bar
              key={String(m.model)}
              label={String(m.model)}
              sub={`KS ${fmtNum(num(m.ks_distance), 2)}`}
              value={v}
              scale={scale}
              refAt={emp}
              text={fmtPct(v)}
            />
          );
        })}
      </div>
    </div>
  );
}

const W = 560;
const H = 200;
const PAD = { l: 44, r: 12, t: 10, b: 26 };

function scaler(values: number[], lo: number, hi: number) {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || Math.abs(max) || 1;
  return (v: number) => lo + ((v - min) / span) * (hi - lo);
}

function Axes({ xLabels, yLabels }: { xLabels: [string, string]; yLabels: [string, string] }) {
  return (
    <>
      <line className={styles.axis} x1={PAD.l} x2={W - PAD.r} y1={H - PAD.b} y2={H - PAD.b} />
      <line className={styles.axis} x1={PAD.l} x2={PAD.l} y1={PAD.t} y2={H - PAD.b} />
      <text x={PAD.l} y={H - 8}>{xLabels[0]}</text>
      <text x={W - PAD.r} y={H - 8} textAnchor="end">{xLabels[1]}</text>
      <text x={PAD.l - 6} y={H - PAD.b} textAnchor="end">{yLabels[0]}</text>
      <text x={PAD.l - 6} y={PAD.t + 8} textAnchor="end">{yLabels[1]}</text>
    </>
  );
}

function TrendChart({ result, unit }: { result: Result; unit: string | null }) {
  const pts = rows(result, "observations");
  const t = pts.map((p) => num(p.t) ?? 0);
  const y = pts.map((p) => num(p.value) ?? 0).concat(pts.map((p) => num(p.fitted) ?? 0));
  const sx = scaler(t, PAD.l, W - PAD.r);
  const sy = scaler(y, H - PAD.b, PAD.t);
  const first = pts[0];
  const last = pts[pts.length - 1];
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>Every point (dots) and the fitted straight line{unit ? ` · ${unit}` : ""}</div>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label="Trend over time">
        <Axes
          xLabels={[String(first?.time ?? ""), String(last?.time ?? "")]}
          yLabels={[fmtNum(Math.min(...y)), fmtNum(Math.max(...y))]}
        />
        {pts.map((p, i) => (
          <circle key={i} className={styles.dot} cx={sx(num(p.t) ?? 0)} cy={sy(num(p.value) ?? 0)} r={pts.length > 120 ? 1.8 : 3} />
        ))}
        {first && last && (
          <path
            className={styles.fitLine}
            d={`M${sx(num(first.t) ?? 0)},${sy(num(first.fitted) ?? 0)} L${sx(num(last.t) ?? 0)},${sy(num(last.fitted) ?? 0)}`}
          />
        )}
      </svg>
    </div>
  );
}

function ScatterChart({ result }: { result: Result }) {
  const pts = rows(result, result.views[0]?.data_ref ?? "observations");
  const xs = pts.map((p) => num(p.x) ?? 0);
  const ys = pts.map((p) => num(p.y) ?? 0);
  const roles = Object.fromEntries(result.design.variables.map((v) => [v.role, v.name]));
  const sx = scaler(xs, PAD.l, W - PAD.r);
  const sy = scaler(ys, H - PAD.b, PAD.t);
  const a = num(stat(result, "intercept")?.value);
  const b = num(stat(result, "slope")?.value);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const line = result.method === "ols_simple" && a != null && b != null;
  const yMin = Math.min(...ys);
  const yMax = Math.max(...ys);
  const clampY = (v: number) => Math.max(yMin, Math.min(yMax, v));
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>
        {roles.y ?? "y"} against {roles.x ?? roles.x1 ?? "x"}
        {line ? " · fitted line from the reported intercept and slope" : ""}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label="Scatter plot">
        <Axes xLabels={[fmtNum(x0), fmtNum(x1)]} yLabels={[fmtNum(yMin), fmtNum(yMax)]} />
        {pts.map((p, i) => (
          <circle key={i} className={styles.dot} cx={sx(num(p.x) ?? 0)} cy={sy(num(p.y) ?? 0)} r={pts.length > 200 ? 1.8 : 3} />
        ))}
        {line && (
          <path
            className={styles.fitLine}
            d={`M${sx(x0)},${sy(clampY(a + b * x0))} L${sx(x1)},${sy(clampY(a + b * x1))}`}
          />
        )}
      </svg>
    </div>
  );
}

function GroupsChart({ result, unit }: { result: Result; unit: string | null }) {
  const groups = rows(result, "observations");
  const all = groups.flatMap((g) => (Array.isArray(g.values) ? g.values : []));
  const rowH = 34;
  const h = PAD.t + groups.length * rowH + PAD.b;
  const sx = scaler(all, 110, W - PAD.r);
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>Every row by group{unit ? ` · ${unit}` : ""}</div>
      <svg viewBox={`0 0 ${W} ${h}`} className={styles.svg} role="img" aria-label="Groups">
        <line className={styles.axis} x1={110} x2={W - PAD.r} y1={h - PAD.b} y2={h - PAD.b} />
        <text x={110} y={h - 8}>{fmtNum(Math.min(...all))}</text>
        <text x={W - PAD.r} y={h - 8} textAnchor="end">{fmtNum(Math.max(...all))}</text>
        {groups.map((g, gi) => {
          const values = Array.isArray(g.values) ? g.values : [];
          const cy = PAD.t + gi * rowH + rowH / 2;
          return (
            <g key={String(g.label)}>
              <text x={8} y={cy + 4}>
                {String(g.label)} (n={values.length})
              </text>
              {values.map((v, i) => (
                <circle
                  key={i}
                  className={gi % 2 ? styles.dotWarm : styles.dot}
                  cx={sx(v)}
                  cy={cy + (((i * 7919) % 13) - 6)}
                  r={values.length > 150 ? 1.8 : 2.8}
                />
              ))}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function StripChart({ result, unit }: { result: Result; unit: string | null }) {
  const values = rows(result, "observations").map((r) => num(r.value) ?? 0);
  const h = 70;
  const sx = scaler(values, PAD.l, W - PAD.r);
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>Every value{unit ? ` · ${unit}` : ""}</div>
      <svg viewBox={`0 0 ${W} ${h}`} className={styles.svg} role="img" aria-label="Values">
        <line className={styles.axis} x1={PAD.l} x2={W - PAD.r} y1={h - 24} y2={h - 24} />
        <text x={PAD.l} y={h - 6}>{fmtNum(Math.min(...values))}</text>
        <text x={W - PAD.r} y={h - 6} textAnchor="end">{fmtNum(Math.max(...values))}</text>
        {values.map((v, i) => (
          <circle key={i} className={styles.dot} cx={sx(v)} cy={h - 36 + (((i * 7919) % 15) - 7)} r={values.length > 150 ? 1.8 : 3} />
        ))}
      </svg>
    </div>
  );
}

function CountsChart({ result }: { result: Result }) {
  const cells = rows(result, result.views[0]?.data_ref ?? "observations");
  const rowsL = useMemo(() => Array.from(new Set(cells.map((c) => String(c.row)))), [cells]);
  const cols = useMemo(() => Array.from(new Set(cells.map((c) => String(c.col)))), [cells]);
  const max = Math.max(1, ...cells.map((c) => num(c.count) ?? 0));
  const roles = Object.fromEntries(result.design.variables.map((v) => [v.role, v.name]));
  return (
    <div className={styles.chartBox}>
      <div className={styles.chartTitle}>
        Rows in each {roles.row ?? "row"} × {roles.col ?? "column"} combination
      </div>
      <div className={styles.tiles} style={{ gridTemplateColumns: `minmax(70px,120px) repeat(${cols.length}, 1fr)` }}>
        <span />
        {cols.map((c) => (
          <span key={c} className={styles.tileHead}>{c}</span>
        ))}
        {rowsL.map((r) => (
          <FragmentRow key={r} label={r} cols={cols} cells={cells} max={max} />
        ))}
      </div>
    </div>
  );
}

function FragmentRow({
  label,
  cols,
  cells,
  max,
}: {
  label: string;
  cols: string[];
  cells: ReturnType<typeof rows>;
  max: number;
}) {
  return (
    <>
      <span className={styles.tileHead} style={{ textAlign: "left", alignSelf: "center" }}>{label}</span>
      {cols.map((c) => {
        const n = num(cells.find((x) => String(x.row) === label && String(x.col) === c)?.count) ?? 0;
        return (
          <span key={c} className={styles.tile} style={{ background: `rgba(var(--bp-rgb),${0.08 + 0.42 * (n / max)})` }}>
            {n}
          </span>
        );
      })}
    </>
  );
}
