"use client";

import { useMemo, useState } from "react";
import {
  crossingThreshold,
  fmtPp,
  fmtRate,
  fmtUnit,
  fmtValue,
  medianThreshold,
  thresholdView,
  verdictAt,
  type CatalogueGrid,
  type VerdictKind,
} from "@/lib/catalogue";
import styles from "./source.module.css";

const VERDICT_CLASS: Record<VerdictKind, string> = {
  supported: styles.vSupported,
  weaker: styles.vWeaker,
  disappears: styles.vDisappears,
  reverses: styles.vReverses,
  insufficient: styles.vInsufficient,
};

/**
 * The generic Breakpoint threshold instrument.
 *
 * Every grid point is exact server output (Fraction counts, Wilson CIs);
 * this component only looks up the two points that bracket the slider and
 * linearly blends them — the same contract as the football workbench.
 */
export function SourceInstrument({
  grid,
  units,
}: {
  grid: CatalogueGrid;
  units: Record<string, string>;
}) {
  const [t, setT] = useState<number>(() => medianThreshold(grid));
  const view = thresholdView(grid, t);
  const defaultT = useMemo(() => medianThreshold(grid), [grid]);
  const verdict = useMemo(() => verdictAt(grid, defaultT, t), [grid, defaultT, t]);
  const cross = useMemo(() => crossingThreshold(grid), [grid]);
  const unit = fmtUnit(units[grid.numeric]);
  const showUnit = unit && unit !== "%" ? ` ${unit}` : "";

  const chart = useMemo(() => {
    const values = grid.points.map((p) =>
      grid.outcome && p.above.rate != null && p.below.rate != null
        ? p.above.rate - p.below.rate
        : p.share_above - 0.5
    );
    // Never divide by a whisper: keep a floor so tiny gaps don't read as loud.
    const maxAbs = Math.max(...values.map((v) => Math.abs(v)), 0.05);
    return { values, maxAbs };
  }, [grid]);

  const span = grid.max - grid.min || 1;
  const pos = (v: number) => ((v - grid.min) / span) * 100;

  return (
    <section className={styles.instrument} aria-label="Threshold instrument">
      <div className={styles.vegas}>
        <div className={styles.headRow}>
          <div>
            <span className={styles.eyebrow}>Move the cutoff</span>
            <p className={styles.headline}>
              “Does the answer survive a different cutoff for {grid.numeric}?”
            </p>
          </div>
          <div className={styles.defaultChip}>
            default&nbsp;
            <button
              type="button"
              onClick={() => setT(defaultT)}
              title="Jump back to the default cutoff"
            >
              {fmtValue(defaultT)}
              {showUnit}
            </button>
          </div>
        </div>

        <div className={styles.sliderBlock}>
          <input
            aria-label={`Cutoff for ${grid.numeric}`}
            max={grid.max}
            min={grid.min}
            step={grid.step}
            style={{
              background: `linear-gradient(90deg, #5148bd ${pos(t)}%, #e6e7ee ${pos(t)}%)`,
            }}
            type="range"
            value={t}
            onChange={(e) => setT(Number(e.target.value))}
          />
          <div className={styles.sliderMarks} aria-hidden="true">
            {cross !== null && (
              <span className={styles.crossMark} style={{ left: pos(cross) + "%" }} />
            )}
            <span className={styles.nowMark} style={{ left: pos(t) + "%" }} />
            <span className={styles.minLabel}>
              {fmtValue(grid.min)}
              {showUnit}
            </span>
            <span className={styles.maxLabel}>
              {fmtValue(grid.max)}
              {showUnit}
            </span>
          </div>
          <div className={styles.sliderLabel}>
            <span className={styles.currentT}>
              cutoff&nbsp;
              <b>{fmtValue(t)}{showUnit}</b>
            </span>
            <span className={styles.sliderHint}>
              {cross !== null
                ? `the gap crosses zero at ${fmtValue(cross)}${showUnit}`
                : "the gap never crosses zero in this range"}
            </span>
            {cross !== null && (
              <button
                onClick={() => setT(cross)}
                type="button"
              >
                jump to the flip point
              </button>
            )}
          </div>
        </div>

        <div
          aria-label="gap across the whole grid"
          className={styles.chart}
        >
          {grid.points.map((p, i) => {
            const v = chart.values[i];
            const h = (Math.abs(v) / chart.maxAbs) * 45;
            return (
              <div
                className={styles.chartBar}
                key={i}
                title={`cutoff ${fmtValue(p.t)}${showUnit}`}
              >
                <i
                  className={
                    v >= 0 ? styles.chartUp : styles.chartDown
                  }
                  style={{ height: Math.max(2, h) + "%" }}
                />
              </div>
            );
          })}
          {cross !== null && (
            <i className={styles.chartCross} style={{ left: pos(cross) + "%" }} />
          )}
          <i
            className={styles.chartNow}
            style={{
              left:
                ((Math.round((t - grid.min) / grid.step) /
                  (grid.points.length - 1)) *
                  100) +
                "%",
            }}
          />
        </div>
        <div className={styles.legend}>
          <span>
            <i className={styles.chartUp} /> above leads
          </span>
          <span>
            <i className={styles.chartDown} /> below leads
          </span>
          <span>
            {grid.points.length} exact cutoffs computed by the server
          </span>
        </div>

        <div
          className={styles.verdict + " " + VERDICT_CLASS[verdict.kind]}
          role="status"
        >
          <b>{verdict.title}</b>
          <p>{verdict.detail}</p>
          {verdict.caution && <small>{verdict.caution}</small>}
        </div>

        <div className={styles.faces}>
          <div className={styles.face}>
            <span className={styles.faceTitle}>
              {grid.numeric} ≥ {fmtValue(t)}
              {showUnit}
            </span>
            <div className={styles.faceNumbers}>
              <span className={styles.faceN}>{view.above.n}</span>
              <span className={styles.faceSub}>
                rows · {fmtRate(view.above.share)} of {grid.n}
              </span>
              {view.above.rate !== null && (
                <span className={styles.faceRate}>
                  {grid.outcome} rate {fmtRate(view.above.rate)}
                  {view.above.ci &&
                    ` (${fmtRate(view.above.ci[0])}–${fmtRate(view.above.ci[1])})`}
                </span>
              )}
            </div>
          </div>
          <div className={styles.gapBox}>
            {view.gap !== null ? (
              <>
                <span className={styles.gapPp}>{fmtPp(view.gap)}</span>
                <span className={styles.gapLead}>
                  {view.leader === "above"
                    ? "above side leads"
                    : view.leader === "below"
                      ? "below side leads"
                      : "tied at this cutoff"}
                </span>
              </>
            ) : (
              <span className={styles.gapLead}>no rates to compare</span>
            )}
          </div>
          <div className={styles.face + " " + styles.faceRight}>
            <span className={styles.faceTitle}>
              {grid.numeric} &lt; {fmtValue(t)}
              {showUnit}
            </span>
            <div className={styles.faceNumbers}>
              <span className={styles.faceN}>{view.below.n}</span>
              <span className={styles.faceSub}>
                rows · {fmtRate(view.below.share)} of {grid.n}
              </span>
              {view.below.rate !== null && (
                <span className={styles.faceRate}>
                  {grid.outcome} rate {fmtRate(view.below.rate)}
                  {view.below.ci &&
                    ` (${fmtRate(view.below.ci[0])}–${fmtRate(view.below.ci[1])})`}
                </span>
              )}
            </div>
          </div>
        </div>

        {view.groups && (
          <div className={styles.groups}>
            <span className={styles.groupsTitle}>
              By {grid.group} — share of each group sitting above the cutoff
            </span>
            {view.groups.map((g) => (
              <div className={styles.groupRow} key={g.label}>
                <span className={styles.groupLabel}>
                  {g.label} <small>n={g.n}</small>
                </span>
                <span className={styles.groupTrack}>
                  <i
                    className={styles.groupFill}
                    style={{
                      width:
                        g.shareAbove !== null
                          ? g.shareAbove * 100 + "%"
                          : "0%",
                    }}
                  />
                </span>
                <span className={styles.groupValue}>
                  {g.shareAbove !== null ? fmtRate(g.shareAbove) : "—"}
                  {g.rateAbove !== null &&
                    ` · ${grid.outcome} ${fmtRate(g.rateAbove)}`}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}