"use client";

import { useEffect, useId, useRef } from "react";
import {
  THINKING_STEPS,
  ringsPassed,
  stepIndex,
  stepLabel,
  useThinking,
  type ThinkingState,
  type ThinkingStatus,
  type ThinkingStepId,
} from "./progress";
import styles from "./thinking.module.css";

/*
 * A round labyrinth like the handheld toy. Concentric walls with one gap
 * each; a ball rolls around its channel and drops through the gap when the
 * real step it stands for finishes. Centre = answer ready.
 *
 * Geometry (viewBox 200×200, centre 100,100, angles in degrees, clockwise):
 *   wall k radius  R[k] = 95 − 13k            (k = 0..6)
 *   channel c mid  M[c] = R[c] − 6.5           (c = 0..5, between wall c and c+1)
 *   wall k has its gap at GAP[k]; the ball enters channel c at GAP[c] and
 *   leaves it through GAP[c+1]. A spoke blocks the long way round.
 */
const N = THINKING_STEPS.length; // 6 channels, 7 walls
const C = 100;
const BALL = 4.3;
const WALL = 3.4;
const R = Array.from({ length: N + 1 }, (_, k) => 95 - 13 * k);
const M = Array.from({ length: N }, (_, c) => R[c] - 6.5);
const GAP = [-90, 35, 185, 295, 95, 220, 345];

const rad = (d: number) => (d * Math.PI) / 180;
const wrap = (d: number) => ((((d + 180) % 360) + 360) % 360) - 180;
/** Signed shortest turn from channel c's entry gap to its exit gap. */
const SPAN = Array.from({ length: N }, (_, c) => wrap(GAP[c + 1] - GAP[c]));
const pt = (r: number, a: number) => [C + r * Math.cos(rad(a)), C + r * Math.sin(rad(a))] as const;

function wallPath(k: number): string {
  const r = R[k];
  const half = ((15 / r) * 180) / Math.PI / 2; // gap ≈ 15 units of arc
  const a0 = GAP[k] + half;
  const a1 = GAP[k] + 360 - half;
  const [x0, y0] = pt(r, a0);
  const [x1, y1] = pt(r, a1);
  return `M${x0.toFixed(2)} ${y0.toFixed(2)}A${r} ${r} 0 1 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

function spokePath(c: number): string {
  const a = GAP[c] + SPAN[c] / 2 + 180;
  const [x0, y0] = pt(R[c + 1], a);
  const [x1, y1] = pt(R[c], a);
  return `M${x0.toFixed(2)} ${y0.toFixed(2)}L${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

const WALLS = R.map((_, k) => wallPath(k));
const SPOKES = M.map((_, c) => spokePath(c));

type Waypoint = { a?: number; r?: number; into?: number };

export interface ThinkingMazeProps {
  step: ThinkingStepId;
  status: ThinkingStatus;
  /** Plain-words override for the line under the labyrinth. */
  label?: string;
  /** On failure: what went wrong, in plain words. */
  message?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

export function ThinkingMaze({ step, status, label, message, size = "md", className }: ThinkingMazeProps) {
  const passed = Math.min(ringsPassed({ step, status }), N);
  const done = passed >= N;
  const failed = status === "failed";
  const ballRef = useRef<SVGGElement>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const target = useRef({ passed, failed });
  const gid = useId().replace(/:/g, "");

  useEffect(() => {
    target.current = { passed, failed };
  }, [passed, failed]);

  useEffect(() => {
    const ball = ballRef.current;
    const board = boardRef.current;
    if (!ball || !board) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

    // Ball state: polar position + velocities. Angle is kept unwrapped.
    // Mounted mid-run: start one ring short of where the work is, so only the
    // latest step is animated instead of replaying every ring.
    const start = Math.max(0, Math.min(N - 1, target.current.passed - 1));
    const s = {
      a: GAP[start] + SPAN[start] * 0.4, r: start ? M[start] : 99, va: 0, vr: 0,
      at: start, // channel the ball is in (N = centre)
      base: GAP[start], // unwrapped entry angle of the current channel
      queue: (start ? [] : [{ a: GAP[0] }, { r: M[0] }]) as Waypoint[],
      tiltX: 0, tiltY: 0, t: 0,
    };
    if (!start) s.a = GAP[0] - 28;

    const place = () => {
      const [x, y] = pt(s.r, s.a);
      ball.setAttribute("transform", `translate(${x.toFixed(2)} ${y.toFixed(2)})`);
    };

    const restOf = (c: number) => (c >= N ? { a: s.a, r: 0 } : { a: GAP[c] + SPAN[c] * 0.5, r: M[c] });

    if (reduce.matches) {
      // No motion: show the ball where it stands, nothing else moves.
      const paint = () => {
        const c = target.current.passed;
        const p = restOf(c);
        s.a = p.a; s.r = p.r;
        place();
      };
      paint();
      const id = window.setInterval(paint, 250);
      return () => window.clearInterval(id);
    }

    let raf = 0;
    let last = performance.now();
    const frame = (now: number) => {
      const dt = Math.min(0.033, (now - last) / 1000);
      last = now;
      s.t += dt;
      const goal = target.current;

      // New question (fewer rings passed than where the ball is): start over.
      if (goal.passed < s.at) {
        s.at = 0; s.a = GAP[0] - 28; s.base = GAP[0]; s.r = 99; s.va = 0; s.vr = 0;
        s.queue = [{ a: GAP[0] }, { r: M[0] }];
      }

      // Step finished: roll along the channel to the gap, then drop inward.
      if (!s.queue.length && s.at < goal.passed && !goal.failed) {
        const c = s.at;
        const exit = s.base + SPAN[c];
        s.queue.push({ a: exit }, { r: c + 1 >= N ? 0 : M[c + 1], into: c + 1 });
      }

      let ta: number;
      let tr: number;
      const wp = s.queue[0];
      const hurry = goal.passed - s.at > 1 ? 2.2 : 1;
      const kr = 120 * hurry;
      let k = 42 * hurry, damp = 8.6 * Math.sqrt(hurry), dampR = 12.5 * Math.sqrt(hurry);
      if (wp) {
        ta = wp.a ?? s.a;
        tr = wp.r ?? s.r;
      } else if (s.at >= N) {
        ta = s.a; tr = 0;
      } else if (goal.failed) {
        // Settle gently where it is, a little toward the floor of the channel.
        ta = s.a; tr = M[s.at] + 1.5; damp = 9; dampR = 10;
      } else {
        // Working: the ball wanders along its channel, looking for the gap.
        const f = 0.42 + 0.3 * Math.sin(s.t * 0.9) + 0.08 * Math.sin(s.t * 2.3 + 1);
        ta = s.base + SPAN[s.at] * f;
        tr = M[s.at] + 0.8 * Math.sin(s.t * 3.1);
        k = 9;
      }

      // Springs (slightly under-damped, so it wobbles like a real ball).
      const aa = k * (ta - s.a) - damp * s.va;
      const ar = kr * (tr - s.r) - dampR * s.vr;
      s.va += aa * dt; s.vr += ar * dt;
      s.a += s.va * dt; s.r += s.vr * dt;

      // Walls: bounce softly off the inner and outer wall of the channel.
      if (s.at < N && !(wp && wp.r !== undefined) && s.r < R[0]) {
        const lo = R[s.at + 1] + BALL + WALL / 2;
        const hi = R[s.at] - BALL - WALL / 2;
        if (s.r < lo) { s.r = lo; s.vr = Math.abs(s.vr) * 0.35; }
        if (s.r > hi) { s.r = hi; s.vr = -Math.abs(s.vr) * 0.35; }
      }

      if (wp && Math.abs((wp.a ?? s.a) - s.a) < 2.5 && Math.abs((wp.r ?? s.r) - s.r) < 1.2 && Math.abs(s.va) < 30 && Math.abs(s.vr) < 14) {
        s.queue.shift();
        if (wp.into !== undefined) {
          s.at = wp.into;
          if (s.at < N) s.base = s.a; // entry gap of the new channel, unwrapped
          board.classList.remove(styles.bump);
          void board.offsetWidth;
          board.classList.add(styles.bump);
        }
      }
      place();

      // Tilt the board toward where the ball is being pulled, like hands on the toy.
      const [gx, gy] = pt(tr, ta);
      const [bx, by] = pt(s.r, s.a);
      const settle = goal.failed || s.at >= N ? 0 : 1;
      const fx = Math.max(-1, Math.min(1, (gx - bx) / 30)) * settle;
      const fy = Math.max(-1, Math.min(1, (gy - by) / 30)) * settle;
      s.tiltX += (-fy * 7 - s.tiltX) * Math.min(1, dt * 4);
      s.tiltY += (fx * 7 - s.tiltY) * Math.min(1, dt * 4);
      board.style.setProperty("--tx", s.tiltX.toFixed(2) + "deg");
      board.style.setProperty("--ty", s.tiltY.toFixed(2) + "deg");

      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, []);

  const current = Math.min(stepIndex(step), N - 1);
  const title = done
    ? label ?? "Answer ready"
    : failed
      ? label ?? `Stopped while ${stepLabel(step).charAt(0).toLowerCase()}${stepLabel(step).slice(1)}`
      : label ?? stepLabel(step);

  return (
    <div
      className={[styles.root, styles[size], className].filter(Boolean).join(" ")}
      data-state={done ? "done" : failed ? "failed" : "working"}
      data-step={step}
      role="status"
      aria-live="polite"
    >
      <div className={styles.board} ref={boardRef} aria-hidden="true">
        <svg viewBox="0 0 200 200" className={styles.svg}>
          <defs>
            <radialGradient id={`floor-${gid}`} cx="45%" cy="40%" r="70%">
              <stop offset="0" stopColor="var(--bp-panel)" />
              <stop offset="1" stopColor="var(--bp-wash)" />
            </radialGradient>
            <radialGradient id={`ball-${gid}`} cx="35%" cy="32%" r="75%">
              <stop offset="0" stopColor="var(--tm-ball-hi)" />
              <stop offset=".55" stopColor="var(--tm-ball)" />
              <stop offset="1" stopColor="var(--tm-ball-lo)" />
            </radialGradient>
            <radialGradient id={`well-${gid}`} cx="50%" cy="50%" r="50%">
              <stop offset="0" stopColor="var(--bp-accent)" stopOpacity=".28" />
              <stop offset="1" stopColor="var(--bp-accent)" stopOpacity="0" />
            </radialGradient>
            <filter id={`soft-${gid}`} x="-50%" y="-50%" width="200%" height="200%">
              <feGaussianBlur stdDeviation="1.6" />
            </filter>
          </defs>
          <circle cx={C} cy={C} r={99} fill={`url(#floor-${gid})`} />
          <circle cx={C} cy={C} r={16} className={styles.well} fill={`url(#well-${gid})`} />
          {!done && !failed && (
            <circle cx={C} cy={C} r={M[current]} className={styles.lane} />
          )}
          {WALLS.map((d, k) => (
            <path key={`w${k}`} d={d} className={styles.wall} data-passed={k <= passed && k > 0 ? "" : undefined} />
          ))}
          {SPOKES.map((d, c) => (
            <path key={`s${c}`} d={d} className={styles.wall} data-passed={c < passed ? "" : undefined} />
          ))}
          <g ref={ballRef} transform={`translate(${C} ${C - 99})`}>
            <ellipse cx={1.6} cy={2.4} rx={BALL} ry={BALL * 0.8} className={styles.shadow} filter={`url(#soft-${gid})`} />
            <circle r={BALL} fill={`url(#ball-${gid})`} className={styles.ball} />
            <circle cx={-1.5} cy={-1.7} r={1.25} fill="var(--bp-panel)" opacity=".85" />
          </g>
        </svg>
      </div>
      <div className={styles.caption}>
        <strong className={styles.label}>{title}</strong>
        {failed && message ? (
          <span className={styles.message}>{message}</span>
        ) : !done ? (
          <span className={styles.dots} aria-label={`Step ${current + 1} of ${N}`}>
            {THINKING_STEPS.map((s, i) => (
              <i key={s.id} data-on={i < passed ? "done" : i === current ? "now" : undefined} />
            ))}
          </span>
        ) : null}
      </div>
    </div>
  );
}

/** The labyrinth fed by emitThinking() / the window event (for planners). */
export function ThinkingMazeLive(props: Omit<ThinkingMazeProps, "step" | "status"> & { fallback?: ThinkingState }) {
  const live = useThinking() ?? props.fallback ?? null;
  if (!live) return null;
  return <ThinkingMaze {...props} step={live.step} status={live.status} label={props.label ?? live.label} message={props.message ?? live.message} />;
}

export default ThinkingMaze;
