"use client";

import { useMemo, useState } from "react";
import type { Data } from "plotly.js-dist-min";
import { Loader2, Play } from "lucide-react";
import type { Result, SweepPoint, SweepResponse } from "@/types/result";
import { LAB_COLORS, createPlotlyLayout } from "@/lib/plotlyTheme";
import { CardShell } from "./CardShell";
import { PlotlyChart } from "./PlotlyChart";

export interface SweepParamOption {
  value: string;
  label: string;
  min: number | null;
  max: number | null;
  disabled?: boolean;
  hint?: string;
}

interface SweepCardProps {
  result: Result;
  paramOptions: SweepParamOption[];
  currentValueFor: (param: string) => number | null;
  runSweep: (
    runId: string,
    param: string,
    values: number[]
  ) => Promise<SweepResponse>;
  isMock?: boolean;
  index?: number;
  /** Optional defaults from an OpenUI layout (control values, never stats). */
  initialParam?: string;
  initialMin?: number;
  initialMax?: number;
}

const N_POINTS = 25;

function defaultRange(
  option: SweepParamOption | undefined,
  current: number | null
): { min: number; max: number } {
  if (option?.min != null && option?.max != null && option.max > option.min) {
    return { min: option.min, max: option.max };
  }
  if (current != null) {
    const spread = Math.max(Math.abs(current) * 0.25, 0.1);
    return { min: current - spread, max: current + spread };
  }
  return { min: 0, max: 1 };
}

export function SweepCard({
  result,
  paramOptions,
  currentValueFor,
  runSweep,
  isMock = false,
  index = 4,
  initialParam,
  initialMin,
  initialMax,
}: SweepCardProps) {
  const enabled = paramOptions.filter((o) => !o.disabled);
  const [param, setParam] = useState<string>(() => {
    if (initialParam && paramOptions.some((o) => o.value === initialParam)) {
      return initialParam;
    }
    return enabled[0]?.value ?? paramOptions[0]?.value ?? "";
  });
  const initialOption = paramOptions.find((o) => o.value === param);
  const [range, setRange] = useState<{ min: number; max: number }>(() => {
    if (initialMin != null && initialMax != null && initialMax > initialMin) {
      return { min: initialMin, max: initialMax };
    }
    return defaultRange(initialOption, currentValueFor(param));
  });
  const [response, setResponse] = useState<SweepResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const current = param ? currentValueFor(param) : null;

  const values = useMemo(() => {
    const { min, max } = range;
    if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return [];
    return Array.from(
      { length: N_POINTS },
      (_, i) => Number((min + (i * (max - min)) / (N_POINTS - 1)).toFixed(6))
    );
  }, [range]);

  const points: SweepPoint[] = response?.points ?? [];
  const okPoints = points.filter((p) => p.status === "ok");
  const errorPoints = points.filter((p) => p.status === "error");

  const { chartData, chartLayout } = useMemo(() => {
    if (okPoints.length === 0) {
      return { chartData: [] as Data[], chartLayout: createPlotlyLayout() };
    }
    const xs = okPoints.map((p) => p.value);
    const estimates = okPoints.map((p) => p.estimate);
    const custom = okPoints.map((p) => [p.p ?? "—", p.n_used]);
    const hasBand = okPoints.some(
      (p) => p.ci_lower != null && p.ci_upper != null
    );

    const data: Data[] = [];
    if (hasBand) {
      data.push({
        type: "scatter",
        mode: "lines",
        x: xs,
        y: okPoints.map((p) => p.ci_lower),
        line: { width: 0 },
        hoverinfo: "skip",
        showlegend: false,
        connectgaps: false,
      } as Data);
      data.push({
        type: "scatter",
        mode: "lines",
        x: xs,
        y: okPoints.map((p) => p.ci_upper),
        line: { width: 0 },
        fill: "tonexty",
        fillcolor: "rgba(var(--bp-rgb), 0.10)",
        hoverinfo: "skip",
        showlegend: false,
        connectgaps: false,
      } as Data);
    }
    data.push({
      type: "scatter",
      mode: "lines+markers",
      x: xs,
      y: estimates,
      customdata: custom,
      line: { color: LAB_COLORS.accent, width: 2 },
      marker: { size: 5, color: LAB_COLORS.accent },
      connectgaps: false,
      hovertemplate:
        "%{x}<br>estimate %{y}<br>p %{customdata[0]}<br>n_used %{customdata[1]}<extra></extra>",
    } as Data);

    const shapes: Partial<import("plotly.js-dist-min").Layout>["shapes"] = [];
    const annotations: NonNullable<
      import("plotly.js-dist-min").Layout["annotations"]
    > = [];
    if (current != null && current >= range.min && current <= range.max) {
      shapes.push({
        type: "line",
        x0: current,
        x1: current,
        y0: 0,
        y1: 1,
        yref: "paper",
        line: { color: LAB_COLORS.runB, width: 1.5, dash: "dot" },
      });
      annotations.push({
        x: current,
        y: 1,
        yref: "paper",
        text: "current",
        showarrow: false,
        font: { color: LAB_COLORS.runB, size: 10 },
        yanchor: "bottom",
      });
    }

    return {
      chartData: data,
      chartLayout: createPlotlyLayout({
        xaxis: { title: { text: param } },
        yaxis: { title: { text: "estimate" } },
        shapes,
        annotations,
      }),
    };
  }, [okPoints, current, param, range.min, range.max]);

  const handleParamChange = (next: string) => {
    setParam(next);
    const option = paramOptions.find((o) => o.value === next);
    setRange(defaultRange(option, currentValueFor(next)));
    setResponse(null);
    setError(null);
  };

  const handleRun = async () => {
    if (!param || loading || values.length === 0) return;
    setLoading(true);
    setError(null);
    try {
      const res = await runSweep(result.id, param, values);
      setResponse(res);
    } catch (err) {
      setResponse(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const inputClass =
    "w-[86px] rounded-md border border-line bg-bg-2 px-2 py-1 font-mono text-[11px] text-text-hi focus:border-accent focus:outline-none";

  return (
    <CardShell
      componentTag="sweep.sensitivity"
      runId={result.id.slice(0, 8)}
      status={result.status}
      isMock={isMock}
      index={index}
      headerRight={
        <span className="inline-flex items-center gap-1 rounded border border-dashed border-unknown/55 bg-bg-2/50 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-unknown">
          ? exploratory · not counted
        </span>
      }
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <label className="font-mono text-[11px] text-text-mid" htmlFor={`sweep-param-${result.id}`}>
            param
          </label>
          <select
            id={`sweep-param-${result.id}`}
            data-testid="sweep-param"
            value={param}
            onChange={(e) => handleParamChange(e.target.value)}
            className="rounded-md border border-line bg-bg-2 px-2 py-1 font-mono text-[11px] text-text-hi focus:border-accent focus:outline-none"
          >
            {paramOptions.map((o) => (
              <option key={o.value} value={o.value} disabled={o.disabled}>
                {o.label}
                {o.disabled && o.hint ? ` — ${o.hint}` : ""}
              </option>
            ))}
          </select>
          <input
            data-testid="sweep-min"
            type="number"
            step="any"
            value={range.min}
            onChange={(e) =>
              setRange((r) => ({ ...r, min: Number(e.target.value) }))
            }
            className={inputClass}
            aria-label="Sweep range minimum"
          />
          <span className="font-mono text-[11px] text-text-lo">→</span>
          <input
            data-testid="sweep-max"
            type="number"
            step="any"
            value={range.max}
            onChange={(e) =>
              setRange((r) => ({ ...r, max: Number(e.target.value) }))
            }
            className={inputClass}
            aria-label="Sweep range maximum"
          />
          <button
            type="button"
            data-testid="sweep-run"
            onClick={() => void handleRun()}
            disabled={loading || values.length === 0 || !param}
            className="inline-flex items-center gap-1.5 rounded-md border border-accent/55 bg-accent/10 px-2.5 py-1 font-mono text-[11px] text-accent transition-colors hover:bg-accent hover:text-bg-0 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {loading ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Play className="h-3 w-3" />
            )}
            {loading ? "sweeping…" : "Run sweep"}
          </button>
          {current != null && (
            <span className="font-mono text-[11px] text-text-lo">
              current:{" "}
              <span className="font-mono-num text-run-b">{current}</span>
            </span>
          )}
        </div>

        {error && (
          <div
            data-testid="sweep-error"
            className="rounded-md border border-fail/45 bg-fail/10 px-2.5 py-1.5 font-mono text-[11px] text-fail"
          >
            {error}
          </div>
        )}

        {chartData.length > 0 ? (
          <PlotlyChart
            data={chartData}
            layout={chartLayout}
            className="w-full h-[240px]"
          />
        ) : (
          !loading && (
            <div className="rounded-lg border border-line bg-bg-0/60 p-4 font-mono text-[11px] leading-relaxed text-text-lo">
              Pick a parameter and a range, then run the sweep. Each point
              re-executes the pipeline at that value and reports estimate + CI.
              Sweeps are <span className="text-unknown">exploratory</span>:
              they never create hypotheses and never move the session test
              count.
            </div>
          )
        )}

        {response && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] text-text-lo">
            <span data-testid="sweep-id">{response.sweep_id}</span>
            <span>param: {response.param}</span>
            <span>exploratory: {String(response.exploratory)}</span>
            <span>
              {okPoints.length}/{points.length} points ok
            </span>
            {okPoints.length > 0 && (
              <span>
                n_used {Math.min(...okPoints.map((p) => p.n_used))}–
                {Math.max(...okPoints.map((p) => p.n_used))}
              </span>
            )}
          </div>
        )}

        {errorPoints.length > 0 && (
          <div className="space-y-1">
            {errorPoints.slice(0, 3).map((p) => (
              <div
                key={p.value}
                className="rounded-md border border-fail/35 bg-fail/5 px-2 py-1 font-mono text-[10px] text-fail"
              >
                {param}={p.value}: {p.error ?? "failed"}
              </div>
            ))}
            {errorPoints.length > 3 && (
              <div className="font-mono text-[10px] text-text-lo">
                +{errorPoints.length - 3} more failed points
              </div>
            )}
          </div>
        )}
      </div>
    </CardShell>
  );
}