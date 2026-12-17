"use client";

import { X } from "lucide-react";
import type { CompareResponse } from "@/types/result";
import { formatNum } from "@/lib/format";
import { CardShell } from "./CardShell";

interface RunCompareCardProps {
  comparison: CompareResponse;
  isMock?: boolean;
  onClose: () => void;
}

export function RunCompareCard({
  comparison,
  isMock = false,
  onClose,
}: RunCompareCardProps) {
  const { a, b, metrics } = comparison;

  const allParamKeys = Array.from(
    new Set([...Object.keys(a.params), ...Object.keys(b.params)])
  );

  return (
    <CardShell
      componentTag="run.compare"
      runId={`${a.id.slice(0, 8)} → ${b.id.slice(0, 8)}`}
      isMock={isMock}
      index={3}
      headerRight={
        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1 rounded border border-line bg-bg-2 px-2 py-0.5 font-mono text-[11px] text-text-mid hover:text-text-hi"
        >
          <X className="h-3 w-3" /> close
        </button>
      }
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
          <div className="flex items-center gap-3 font-mono">
            <span className="inline-flex items-center gap-1.5 text-run-a" title={a.id}>
              <span className="h-2 w-2 rounded-full bg-run-a" />
              A: {a.id.slice(0, 8)}
            </span>
            <span className="text-text-lo">vs</span>
            <span className="inline-flex items-center gap-1.5 text-run-b" title={b.id}>
              <span className="h-2 w-2 rounded-full bg-run-b" />
              B: {b.id.slice(0, 8)}
            </span>
          </div>
          <span className="font-mono text-[11px] text-text-lo">
            method: {a.method} / {b.method}
          </span>
        </div>

        <div className="overflow-hidden rounded-lg border border-line bg-bg-0/70">
          <table className="w-full text-left font-mono-num text-[12px]">
            <thead className="border-b border-line bg-bg-2/70 font-mono text-[10px] uppercase text-text-lo">
              <tr>
                <th className="px-3 py-2 font-medium">Input / Metric</th>
                <th className="px-3 py-2 font-medium text-right text-run-a">
                  A ({a.id.slice(0, 8)})
                </th>
                <th className="px-3 py-2 font-medium text-right text-run-b">
                  B ({b.id.slice(0, 8)})
                </th>
                <th className="px-3 py-2 font-medium text-right">Δ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {allParamKeys.map((key) => {
                const va = a.params[key]?.value;
                const vb = b.params[key]?.value;
                const changed = va !== vb;
                return (
                  <tr
                    key={`param-${key}`}
                    className={changed ? "border-l-2 border-l-accent bg-accent/[0.03]" : ""}
                  >
                    <td className="px-3 py-1.5 font-mono text-[11px] text-text-mid">
                      param.{key}
                    </td>
                    <td className="px-3 py-1.5 text-right text-text-hi">
                      {va !== undefined ? String(va) : "—"}
                    </td>
                    <td className="px-3 py-1.5 text-right text-text-hi">
                      {vb !== undefined ? String(vb) : "—"}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono text-[11px] text-text-lo">
                      {changed ? "changed" : "—"}
                    </td>
                  </tr>
                );
              })}

              {metrics.map((row) => (
                <tr key={`metric-${row.name}`}>
                  <td className="px-3 py-1.5 font-mono text-[11px] text-text-mid">
                    {row.name}
                  </td>
                  <td className="px-3 py-1.5 text-right text-text-hi">
                    {typeof row.a === "number"
                      ? formatNum(row.a, 4)
                      : row.a ?? "—"}
                  </td>
                  <td className="px-3 py-1.5 text-right text-text-hi">
                    {typeof row.b === "number"
                      ? formatNum(row.b, 4)
                      : row.b ?? "—"}
                  </td>
                  <td className="px-3 py-1.5 text-right">
                    {row.comparable && row.absolute_difference !== undefined ? (
                      <span className="text-text-hi">
                        {formatNum(row.absolute_difference, 4)}
                      </span>
                    ) : (
                      <span className="font-mono text-[11px] text-text-lo">
                        non-comparable
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </CardShell>
  );
}
