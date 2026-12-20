"use client";

import type { CI } from "@/types/result";

interface CIRulerProps {
  value: number;
  ci?: CI | null;
  nullValue?: number;
  unit?: string | null;
  ghost?: {
    value: number;
    ci?: CI | null;
    label?: string;
  } | null;
  accentColor?: "run-a" | "run-b";
}

export function CIRuler({
  value,
  ci,
  nullValue = 0,
  unit,
  ghost,
  accentColor = "run-a",
}: CIRulerProps) {
  const candidates = [value, nullValue];
  if (ci) candidates.push(ci.lower, ci.upper);
  if (ghost) {
    candidates.push(ghost.value);
    if (ghost.ci) candidates.push(ghost.ci.lower, ghost.ci.upper);
  }

  const rawMin = Math.min(...candidates);
  const rawMax = Math.max(...candidates);
  const span = Math.max(rawMax - rawMin, 1);
  const pad = span * 0.16;
  const domainMin = rawMin - pad;
  const domainMax = rawMax + pad;

  const toPct = (x: number) =>
    ((x - domainMin) / (domainMax - domainMin)) * 100;

  const nullPct = toPct(nullValue);
  const valPct = toPct(value);
  const barColor =
    accentColor === "run-b" ? "bg-run-b" : "bg-run-a";
  const dotColor =
    accentColor === "run-b"
      ? "bg-run-b shadow-[0_0_10px_rgba(var(--bp-rgb),0.65)]"
      : "bg-run-a shadow-[0_0_10px_rgba(var(--bp-rgb),0.65)]";

  return (
    <div className="rounded-lg border border-line bg-bg-0/70 px-3.5 py-3 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
          CI Ruler {unit ? `(${unit})` : ""}
        </span>
        {ci ? (
          <span className="font-mono-num text-[12px] text-text-hi">
            {value.toFixed(2)}{" "}
            <span className="text-text-mid">
              [{ci.lower.toFixed(4)}, {ci.upper.toFixed(4)}]
            </span>{" "}
            <span className="text-text-lo">
              {Math.round(ci.level * 100)}% ({ci.method})
            </span>
          </span>
        ) : (
          <span className="font-mono text-[11px] text-text-lo">
            {value.toFixed(4)} · no CI for this method
          </span>
        )}
      </div>

      <div className="relative h-9 select-none">
        {/* Baseline ruler axis */}
        <div className="absolute left-0 right-0 top-1/2 h-px -translate-y-1/2 bg-line" />

        {/* Null reference tick */}
        <div
          className="absolute top-1 bottom-1 w-px border-l border-dashed border-text-mid/70"
          style={{ left: `${nullPct}%` }}
          title={`Null reference (${nullValue})`}
        >
          <span className="absolute -bottom-3.5 -translate-x-1/2 font-mono-num text-[10px] text-text-lo">
            {nullValue}
          </span>
        </div>

        {/* Ghost parent run ruler (25% opacity) */}
        {ghost && (
          <div className="opacity-25">
            {ghost.ci && (
              <div
                className="absolute top-[64%] h-1 -translate-y-1/2 rounded-full bg-text-mid"
                style={{
                  left: `${toPct(ghost.ci.lower)}%`,
                  width: `${Math.max(
                    toPct(ghost.ci.upper) - toPct(ghost.ci.lower),
                    1
                  )}%`,
                }}
              />
            )}
            <div
              className="absolute top-[64%] h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-text-mid bg-bg-0"
              style={{ left: `${toPct(ghost.value)}%` }}
              title={`Previous run (${ghost.label ?? "parent"}): ${ghost.value.toFixed(4)}`}
            />
          </div>
        )}

        {/* Active CI bar */}
        {ci && (
          <div
            className={`absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full ${barColor} opacity-85 transition-all duration-300`}
            style={{
              left: `${toPct(ci.lower)}%`,
              width: `${Math.max(toPct(ci.upper) - toPct(ci.lower), 1)}%`,
            }}
          />
        )}

        {/* Active point estimate dot */}
        <div
          className={`absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-bg-0 transition-all duration-300 ${dotColor}`}
          style={{ left: `${valPct}%` }}
          title={`Point estimate: ${value.toFixed(4)}`}
        />
      </div>

      <div className="flex items-center justify-between pt-1 font-mono-num text-[10px] text-text-lo">
        <span>{domainMin.toFixed(2)}</span>
        {ci && (
          <span>
            crosses null ({nullValue}):{" "}
            <span
              className={
                ci.lower <= nullValue && ci.upper >= nullValue
                  ? "text-warn"
                  : "text-ok"
              }
            >
              {ci.lower <= nullValue && ci.upper >= nullValue ? "yes" : "no"}
            </span>
          </span>
        )}
        <span>{domainMax.toFixed(2)}</span>
      </div>
    </div>
  );
}
