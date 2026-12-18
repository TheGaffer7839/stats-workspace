"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Data } from "plotly.js-dist-min";
import { X } from "lucide-react";
import {
  FUNCTION_FAMILIES,
  clampDegree,
  coefficientSpecs,
  familyLabel,
  formatFormula,
  initialCoefficients,
  sampleCurve,
  type Coefficients,
  type FunctionFamily,
} from "@/lib/functionExplorer";
import { LAB_COLORS, createPlotlyLayout } from "@/lib/plotlyTheme";
import { CardShell } from "./CardShell";
import { PlotlyChart } from "./PlotlyChart";

interface FunctionExplorerProps {
  family: FunctionFamily;
  degree?: number;
  index?: number;
  onClose?: () => void;
}

function sameCoefficients(a: Coefficients, b: Coefficients): boolean {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  return [...keys].every((k) => a[k] === b[k]);
}

export function FunctionExplorer({
  family: initialFamily,
  degree: initialDegree = 3,
  index = 0,
  onClose,
}: FunctionExplorerProps) {
  const [family, setFamily] = useState<FunctionFamily>(initialFamily);
  const [degree, setDegree] = useState<number>(clampDegree(initialDegree));
  const [coeffs, setCoeffs] = useState<Coefficients>(() =>
    initialCoefficients(initialFamily, clampDegree(initialDegree))
  );
  // Curve before the current interaction (shown while dragging) and the
  // previous committed curve (shown after a change).
  const [dragStart, setDragStart] = useState<Coefficients | null>(null);
  const [ghost, setGhost] = useState<Coefficients | null>(null);
  const dragStartRef = useRef<Coefficients | null>(null);
  const coeffsRef = useRef<Coefficients>(coeffs);
  const settleTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const specs = coefficientSpecs(family, degree);
  const shownGhost = dragStart ?? ghost;

  // An interaction (drag or a run of key presses) ends on pointer release or
  // after a short pause. The curve from before it becomes the ghost.
  const commitInteraction = () => {
    if (settleTimer.current) clearTimeout(settleTimer.current);
    settleTimer.current = null;
    const start = dragStartRef.current;
    if (start && !sameCoefficients(start, coeffsRef.current)) setGhost(start);
    dragStartRef.current = null;
    setDragStart(null);
  };

  const changeCoefficient = (key: string, value: number) => {
    if (!dragStartRef.current) {
      dragStartRef.current = coeffsRef.current;
      setDragStart(coeffsRef.current);
    }
    const next = { ...coeffsRef.current, [key]: value };
    coeffsRef.current = next;
    setCoeffs(next);
    if (settleTimer.current) clearTimeout(settleTimer.current);
    settleTimer.current = setTimeout(commitInteraction, 800);
  };

  useEffect(
    () => () => {
      if (settleTimer.current) clearTimeout(settleTimer.current);
    },
    []
  );

  const reset = (nextFamily: FunctionFamily, nextDegree: number) => {
    if (settleTimer.current) clearTimeout(settleTimer.current);
    settleTimer.current = null;
    dragStartRef.current = null;
    coeffsRef.current = initialCoefficients(nextFamily, nextDegree);
    setFamily(nextFamily);
    setDegree(nextDegree);
    setCoeffs(coeffsRef.current);
    setDragStart(null);
    setGhost(null);
  };

  const plotData = useMemo<Data[]>(() => {
    const traces: Data[] = [];
    if (shownGhost) {
      const g = sampleCurve(family, shownGhost);
      traces.push({
        x: g.x,
        y: g.y,
        type: "scatter",
        mode: "lines",
        line: { color: LAB_COLORS.runA, width: 2, dash: "dot" },
        opacity: 0.35,
        hoverinfo: "skip",
        connectgaps: false,
        name: "previous",
      });
    }
    const cur = sampleCurve(family, coeffs);
    traces.push({
      x: cur.x,
      y: cur.y,
      type: "scatter",
      mode: "lines",
      line: { color: LAB_COLORS.runB, width: 2.5 },
      connectgaps: false,
      hovertemplate: "x=%{x:.2f}<br>f(x)=%{y:.3f}<extra></extra>",
      name: "current",
    });
    return traces;
  }, [family, coeffs, shownGhost]);

  const layout = useMemo(
    () =>
      createPlotlyLayout({
        margin: { l: 48, r: 16, t: 12, b: 36 },
        transition: { duration: 0, easing: "linear" },
      }),
    []
  );

  return (
    <CardShell
      componentTag="fn.explorer"
      runId={family}
      index={index}
      headerRight={
        onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close function explorer"
            className="rounded-md border border-line bg-bg-2 p-1 text-text-mid hover:text-text-hi"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )
      }
    >
      <div className="grid grid-cols-12 gap-3">
        <div className="col-span-12 space-y-2 xl:col-span-8">
          <div className="rounded-lg border border-line bg-bg-0/70 px-3 py-2 font-mono text-[14px] text-text-hi">
            {formatFormula(family, coeffs, degree)}
          </div>
          {shownGhost && (
            <div className="font-mono text-[11px] text-text-lo">
              <span className="text-run-a">previous: </span>
              {formatFormula(family, shownGhost, degree)}
            </div>
          )}
          <PlotlyChart data={plotData} layout={layout} className="h-[300px] w-full" />
        </div>

        <div className="col-span-12 space-y-3 xl:col-span-4">
          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
              Family
            </div>
            <div className="grid grid-cols-2 gap-1 rounded-lg border border-line bg-bg-0 p-1">
              {FUNCTION_FAMILIES.map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => reset(f, degree)}
                  className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${
                    f === family
                      ? "bg-accent text-bg-0 font-semibold"
                      : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
            <div className="text-[11px] text-text-lo">{familyLabel(family)}</div>
          </div>

          {family === "polynomial" && (
            <div className="space-y-1.5">
              <div className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
                Degree
              </div>
              <div className="grid grid-cols-3 gap-1 rounded-lg border border-line bg-bg-0 p-1">
                {[1, 2, 3].map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => reset("polynomial", d)}
                    className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${
                      d === degree
                        ? "bg-accent text-bg-0 font-semibold"
                        : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>
          )}

          {specs.map((spec) => (
            <div key={spec.key} className="space-y-1.5">
              <div className="flex items-center justify-between font-mono-num text-[11px]">
                <span className="text-text-mid">{spec.label}</span>
                <span className="text-accent font-medium">
                  {(coeffs[spec.key] ?? spec.initial).toFixed(2)}
                </span>
              </div>
              <input
                type="range"
                aria-label={spec.label}
                min={spec.min}
                max={spec.max}
                step={spec.step}
                value={coeffs[spec.key] ?? spec.initial}
                onChange={(e) => {
                  const value = Number(e.target.value);
                  if (!Number.isFinite(value)) return;
                  changeCoefficient(spec.key, value);
                }}
                onPointerUp={commitInteraction}
                onBlur={commitInteraction}
                className="lab-slider w-full"
              />
              <div className="flex justify-between font-mono-num text-[10px] text-text-lo">
                <span>{spec.min}</span>
                <span>{spec.max}</span>
              </div>
            </div>
          ))}

          <p className="text-[11px] leading-snug text-text-lo">
            Curve computed in the browser from a fixed formula. No model output
            is evaluated.
          </p>
        </div>
      </div>
    </CardShell>
  );
}
