"use client";

import { useMemo } from "react";
import type { Data } from "plotly.js-dist-min";
import type { Result } from "@/types/result";
import { LAB_COLORS, createPlotlyLayout } from "@/lib/plotlyTheme";
import { findStat, formatNum } from "@/lib/format";
import { isSimulatedRun } from "@/lib/sim";
import { CardShell } from "./CardShell";
import { CIRuler } from "./CIRuler";
import { NumberRoll } from "./NumberRoll";
import { PlotlyChart } from "./PlotlyChart";

interface GroupRow {
  label: string;
  values: number[];
}

interface CompareGroupsProps {
  result: Result;
  dataRef?: string;
  ghostResult?: Result | null;
  isMock?: boolean;
  index?: number;
  embedded?: boolean;
}

function extractGroups(result: Result, dataRef: string): GroupRow[] {
  const payload = result.data[dataRef];
  if (!payload || !Array.isArray(payload.values_or_artifact_ref)) return [];
  return payload.values_or_artifact_ref
    .filter(
      (row): row is { label: string; values: number[] } =>
        typeof row.label === "string" && Array.isArray(row.values)
    )
    .map((row) => ({ label: row.label, values: row.values }));
}

function extractPoints(
  result: Result,
  dataRef: string
): { x: number[]; y: number[] } | null {
  const payload = result.data[dataRef];
  if (!payload || !Array.isArray(payload.values_or_artifact_ref)) return null;
  const x: number[] = [];
  const y: number[] = [];
  for (const row of payload.values_or_artifact_ref) {
    if (typeof row.x === "number" && typeof row.y === "number") {
      x.push(row.x);
      y.push(row.y);
    }
  }
  return x.length > 0 ? { x, y } : null;
}

function extractValues(result: Result, dataRef: string): number[] {
  const payload = result.data[dataRef];
  if (!payload || !Array.isArray(payload.values_or_artifact_ref)) return [];
  const out: number[] = [];
  for (const row of payload.values_or_artifact_ref) {
    if (typeof row.value === "number") out.push(row.value);
  }
  return out;
}

export function CompareGroups({
  result,
  dataRef = "observations",
  ghostResult = null,
  isMock = false,
  index = 1,
  embedded = false,
}: CompareGroupsProps) {
  const payloadKind = result.data[dataRef]?.kind ?? "groups";

  const groups = useMemo(
    () => (payloadKind === "groups" ? extractGroups(result, dataRef) : []),
    [result, dataRef, payloadKind]
  );

  const ghostGroups = useMemo(
    () =>
      ghostResult && payloadKind === "groups"
        ? extractGroups(ghostResult, dataRef)
        : [],
    [ghostResult, dataRef, payloadKind]
  );

  const points = useMemo(
    () => (payloadKind === "points" ? extractPoints(result, dataRef) : null),
    [result, dataRef, payloadKind]
  );

  const singleValues = useMemo(
    () => (payloadKind === "values" ? extractValues(result, dataRef) : []),
    [result, dataRef, payloadKind]
  );

  const diffStat = findStat(result, "mean_difference");
  const meanAStat = findStat(result, "mean_a");
  const meanBStat = findStat(result, "mean_b");
  const ghostDiffStat = ghostResult
    ? findStat(ghostResult, "mean_difference")
    : undefined;
  const rStat = findStat(result, "r");

  const plotData = useMemo<Data[]>(() => {
    if (payloadKind === "points" && points) {
      return [
        {
          type: "scatter",
          mode: "markers",
          x: points.x,
          y: points.y,
          marker: {
            color: LAB_COLORS.runA,
            size: 8,
            line: { color: LAB_COLORS.bg0, width: 1 },
          },
          hovertemplate: "x: %{x}<br>y: %{y}<extra></extra>",
        } as Data,
      ];
    }

    if (payloadKind === "values" && singleValues.length > 0) {
      return [
        {
          type: "histogram",
          x: singleValues,
          marker: {
            color: "rgba(var(--bp-rgb), 0.55)",
            line: { color: LAB_COLORS.runA, width: 1 },
          },
        } as Data,
      ];
    }

    const traces: Data[] = [];
    const colors = [LAB_COLORS.runA, LAB_COLORS.runB];

    if (ghostResult && ghostGroups.length > 0) {
      ghostGroups.forEach((g, idx) => {
        const c = colors[idx % colors.length];
        traces.push({
          type: "box",
          name: `${g.label} (prev)`,
          y: g.values,
          x: g.values.map(() => g.label),
          boxpoints: "all",
          jitter: 0.28,
          pointpos: -0.35,
          opacity: 0.25,
          fillcolor: "rgba(0,0,0,0)",
          line: { color: c, width: 1, dash: "dot" },
          marker: { color: c, size: 5, symbol: "circle-open" },
          hoverinfo: "skip",
        } as Data);
      });
    }

    groups.forEach((g, idx) => {
      const c = colors[idx % colors.length];
      traces.push({
        type: "box",
        name: g.label,
        y: g.values,
        x: g.values.map(() => g.label),
        boxpoints: "all",
        jitter: 0.28,
        pointpos: 0,
        boxmean: true,
        fillcolor:
          idx === 0
            ? "rgba(var(--bp-rgb), 0.10)"
            : "rgba(var(--bp-rgb), 0.10)",
        line: { color: c, width: 1.5 },
        marker: {
          color: c,
          size: 8,
          line: { color: LAB_COLORS.bg0, width: 1 },
        },
        hovertemplate: `${g.label}<br>value: %{y}<extra></extra>`,
      } as Data);
    });

    return traces;
  }, [payloadKind, points, singleValues, groups, ghostGroups, ghostResult]);

  const valueVar = result.design.variables.find((v) => v.role === "value");
  const xVar = result.design.variables.find((v) => v.role === "x");
  const yVar = result.design.variables.find((v) => v.role === "y");

  const yLabel =
    payloadKind === "points"
      ? yVar?.name ?? "y"
      : payloadKind === "values"
        ? "count"
        : valueVar
          ? `${valueVar.name}${valueVar.unit ? ` (${valueVar.unit})` : ""}`
          : "value";

  const plotLayout = useMemo(
    () =>
      createPlotlyLayout({
        margin: { l: 48, r: 16, t: 10, b: 36 },
        yaxis: {
          title: { text: yLabel },
          zeroline: false,
        },
        xaxis:
          payloadKind === "groups"
            ? { type: "category" }
            : {
                title: {
                  text:
                    payloadKind === "points"
                      ? xVar?.name ?? "x"
                      : valueVar?.name ?? "value",
                },
              },
      }),
    [yLabel, payloadKind, xVar?.name, valueVar?.name]
  );

  const warningMessages = [
    ...(result.data_issues?.warnings ?? []),
    ...result.assumptions
      .filter((a) => a.passed === false)
      .map((a) => `${a.check}: ${a.detail}`),
  ];

  const componentLabel =
    result.views[0]?.component ??
    (payloadKind === "points"
      ? "relationship.scatter"
      : payloadKind === "values"
        ? "describe.distribution"
        : "compare.groups");

  const innerContent = (
    <div className="space-y-3">
      {(result.status === "blocked" || result.status === "error") &&
        result.error && (
          <div className="rounded-lg border border-fail/50 bg-fail/10 p-3 font-mono text-[12px] text-fail">
            {result.error}
          </div>
        )}

      {result.status === "warning" && warningMessages.length > 0 && (
        <div className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 font-mono text-[11px] text-warn space-y-0.5">
          {warningMessages.map((w) => (
            <div key={w}>! {w}</div>
          ))}
        </div>
      )}

      {/* Custom React legend chips & hero readouts */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {payloadKind === "groups" &&
            groups.map((g, idx) => {
              const isA = idx === 0;
              const meanVal = isA ? meanAStat?.value : meanBStat?.value;
              return (
                <div
                  key={g.label}
                  className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-[12px] ${
                    isA
                      ? "border-run-a/40 bg-run-a/10 text-text-hi"
                      : "border-run-b/40 bg-run-b/10 text-text-hi"
                  }`}
                >
                  <span
                    className={`h-2 w-2 rounded-full ${
                      isA ? "bg-run-a" : "bg-run-b"
                    }`}
                  />
                  <span className="font-medium">{g.label}</span>
                  <span className="font-mono-num text-[11px] text-text-mid">
                    n={g.values.length}
                  </span>
                  {typeof meanVal === "number" && (
                    <span className="font-mono-num text-[11px] text-text-lo">
                      μ={meanVal.toFixed(2)}
                    </span>
                  )}
                </div>
              );
            })}

          {ghostResult && payloadKind === "groups" && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-line bg-bg-2/50 px-2 py-1 font-mono text-[11px] text-text-lo">
              <span className="h-2 w-2 rounded-full border border-text-mid opacity-40" />
              ghost: {ghostResult.id.slice(0, 8)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-4 font-mono-num text-[12px]">
          {typeof diffStat?.value === "number" && (
            <div className="text-right">
              <span className="block text-[10px] uppercase text-text-lo">
                Δ Mean
              </span>
              <span className="text-[14px] font-semibold text-text-hi">
                <NumberRoll
                  value={diffStat.value}
                  decimals={2}
                  prefix={diffStat.value > 0 ? "+" : ""}
                />
              </span>
            </div>
          )}

          {typeof rStat?.value === "number" && (
            <div className="text-right">
              <span className="block text-[10px] uppercase text-text-lo">
                Pearson r
              </span>
              <span className="text-[14px] font-semibold text-text-hi">
                <NumberRoll value={rStat.value} decimals={4} />
              </span>
            </div>
          )}

          {result.test && (
            <>
              <div className="text-right">
                <span className="block text-[10px] uppercase text-text-lo">
                  Statistic
                </span>
                <span className="text-[14px] font-semibold text-text-hi">
                  <NumberRoll value={result.test.statistic} decimals={4} />
                </span>
              </div>
              <div className="text-right">
                <span className="block text-[10px] uppercase text-text-lo">
                  p-value
                </span>
                <span className="text-[14px] font-semibold text-text-hi">
                  <NumberRoll value={result.test.p} decimals={4} />
                </span>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Plotly Visual */}
      {plotData.length > 0 && (
        <div className="rounded-lg border border-line bg-bg-0/55 px-2 pt-2 pb-1">
          <PlotlyChart
            data={plotData}
            layout={plotLayout}
            className="h-[240px] w-full"
          />
        </div>
      )}

      {/* CI Ruler for mean_difference or r */}
      {typeof diffStat?.value === "number" && (
        <CIRuler
          value={diffStat.value}
          ci={diffStat.ci}
          nullValue={0}
          unit={diffStat.unit}
          ghost={
            typeof ghostDiffStat?.value === "number"
              ? {
                  value: ghostDiffStat.value,
                  ci: ghostDiffStat.ci,
                  label: ghostResult?.id.slice(0, 8),
                }
              : null
          }
        />
      )}

      {typeof rStat?.value === "number" && (
        <CIRuler
          value={rStat.value}
          ci={rStat.ci}
          nullValue={0}
          unit={rStat.unit}
        />
      )}

      {payloadKind === "values" && result.stats.length > 0 && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {result.stats.map((s) => (
            <div
              key={s.name}
              className="rounded-lg border border-line bg-bg-0/70 px-3 py-2"
            >
              <div className="font-mono text-[10px] uppercase text-text-lo">
                {s.name}
              </div>
              <div className="mt-0.5 font-mono-num text-[14px] font-semibold text-text-hi">
                {typeof s.value === "number" ? (
                  <NumberRoll value={s.value} decimals={4} />
                ) : (
                  <span title={s.note ?? undefined}>{s.value ?? "—"}</span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );

  if (embedded) return innerContent;

  return (
    <CardShell
      componentTag={componentLabel}
      runId={result.id.slice(0, 8)}
      status={result.status}
      isMock={isMock}
      simulated={isSimulatedRun(result)}
      index={index}
      headerRight={
        <span className="font-mono text-[11px] text-text-lo">
          {result.method} · {result.design.sampling}
          {result.test?.df ? ` · df=${formatNum(result.test.df, 4)}` : ""}
        </span>
      }
    >
      {innerContent}
    </CardShell>
  );
}
