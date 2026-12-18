"use client";

import { useState } from "react";
import { AlertTriangle, Check, Clock, HelpCircle } from "lucide-react";
import { ProgressLabel, SUMMARY_STAGES } from "@/components/system/ProgressLabel";
import type { IntegrityTestEntry, Result } from "@/types/result";
import type { InterpretationState } from "@/types/plan";
import { findStat, formatNum, formatP } from "@/lib/format";
import { isSimulatedRun } from "@/lib/sim";
import { CardShell } from "./CardShell";
import { CompareGroups } from "./CompareGroups";
import { NumberRoll } from "./NumberRoll";

type InsightTab = "tldr" | "visual" | "technical";

interface InsightCardProps {
  result: Result;
  /** From POST /runs/{id}/interpret. Never invented client-side. */
  interpretation?: InterpretationState | null;
  ghostResult?: Result | null;
  integrityEntry?: IntegrityTestEntry | null;
  isMock?: boolean;
  index?: number;
}

export function InsightCard({
  result,
  interpretation = null,
  ghostResult = null,
  integrityEntry = null,
  isMock = false,
  index = 0,
}: InsightCardProps) {
  const [tab, setTab] = useState<InsightTab>("tldr");

  const simulated = isSimulatedRun(result);
  const diffStat = findStat(result, "mean_difference");
  const diffVal = typeof diffStat?.value === "number" ? diffStat.value : null;
  const ci = diffStat?.ci;
  const resamplingStats = result.stats.filter(
    (s) => s.note === "bootstrap" || s.note === "permutation"
  );

  const adjustedP =
    result.test?.p_adjusted ?? integrityEntry?.bh ?? null;

  return (
    <CardShell
      componentTag="insight.card"
      runId={result.id.slice(0, 8)}
      status={result.status}
      isMock={isMock}
      simulated={simulated}
      index={index}
      headerRight={
        <div
          role="tablist"
          aria-label="Insight detail level"
          className="inline-flex rounded-lg border border-line bg-bg-0 p-0.5 font-mono text-[11px]"
        >
          {(
            [
              { id: "tldr", label: "TL;DR" },
              { id: "visual", label: "Visual" },
              { id: "technical", label: "Technical" },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => setTab(item.id)}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                tab === item.id
                  ? "bg-bg-2 text-accent font-medium"
                  : "text-text-mid hover:text-text-hi"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      }
    >
      {tab === "tldr" && (
        <div className="space-y-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-[24px] font-semibold leading-[1.2] tracking-[-0.02em] text-text-hi">
                {result.question}
              </h1>
              {!isMock && !simulated && interpretation?.status !== "ready" && (
                <span className="inline-flex items-center gap-1 rounded border border-line bg-bg-2 px-2 py-0.5 font-mono text-[11px] text-text-mid">
                  <Clock className="h-3 w-3 text-accent" />
                  backend result
                </span>
              )}
            </div>

            {result.status === "blocked" && result.error && (
              <div
                data-testid="insight-blocked"
                className="rounded-lg border border-fail/45 bg-fail/10 px-3 py-2 font-mono text-[12px] text-fail"
              >
                {result.error}
              </div>
            )}

            {simulated && (
              <p
                className="font-mono text-[11px] text-run-a"
                data-testid="insight-sim-note"
              >
                simulated run — deterministic in-browser computation (seeded
                where resampling is used), labelled so it is never confused
                with a backend result.
              </p>
            )}

            {isMock ? (
              <p className="text-[15px] leading-relaxed text-text-mid">
                Mock fixture: {result.method} ({result.design.sampling}) reports{" "}
                <span className="font-mono-num text-text-hi">
                  Δ={formatNum(diffVal, 2)}
                </span>
                ,{" "}
                <span className="font-mono-num text-text-hi">
                  t={formatNum(result.test?.statistic, 4)}
                </span>
                ,{" "}
                <span className="font-mono-num text-text-hi">
                  df={formatNum(result.test?.df, 4)}
                </span>
                ,{" "}
                <span className="font-mono-num text-text-hi">
                  p={formatP(result.test?.p)}
                </span>
                {ci && (
                  <>
                    , {Math.round(ci.level * 100)}% CI{" "}
                    <span className="font-mono-num text-text-hi">
                      [{ci.lower.toFixed(4)}, {ci.upper.toFixed(4)}]
                    </span>
                  </>
                )}
                .
              </p>
            ) : (
              <InterpretationText state={interpretation} field="tldr" />
            )}
          </div>

          {/* Hero numerical readouts strictly from Result */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {diffVal !== null ? (
              <div className="rounded-lg border border-line bg-bg-2/60 p-3">
                <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                  Mean Difference
                </div>
                <div className="mt-1 text-[20px] font-semibold text-text-hi">
                  <NumberRoll
                    value={diffVal}
                    decimals={2}
                    prefix={diffVal > 0 ? "+" : ""}
                    suffix={diffStat?.unit ? ` ${diffStat.unit}` : ""}
                  />
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-line bg-bg-2/60 p-3">
                <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                  {result.stats[0]?.name ?? "Primary stat"}
                </div>
                <div className="mt-1 text-[20px] font-semibold text-text-hi">
                  {typeof result.stats[0]?.value === "number" ? (
                    <NumberRoll value={result.stats[0].value} decimals={4} />
                  ) : (
                    <span className="font-mono-num text-text-lo">
                      {result.stats[0]?.value ?? "—"}
                    </span>
                  )}
                </div>
              </div>
            )}

            {result.test ? (
              <>
                <div className="rounded-lg border border-line bg-bg-2/60 p-3">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                    Statistic (df)
                  </div>
                  <div className="mt-1 text-[20px] font-semibold text-text-hi">
                    <NumberRoll value={result.test.statistic} decimals={4} />
                    {result.test.df != null && (
                      <span className="ml-1.5 font-mono-num text-[12px] font-normal text-text-mid">
                        ({result.test.df.toFixed(2)})
                      </span>
                    )}
                  </div>
                </div>

                <div className="rounded-lg border border-line bg-bg-2/60 p-3">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                    p-value (raw / BH)
                  </div>
                  <div className="mt-1 text-[20px] font-semibold text-text-hi">
                    <NumberRoll value={result.test.p} decimals={4} />
                    {adjustedP !== null && (
                      <span className="ml-1.5 font-mono-num text-[12px] font-normal text-text-mid">
                        ({formatP(adjustedP)})
                      </span>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <div className="rounded-lg border border-line bg-bg-2/60 p-3">
                <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                  Rows Used
                </div>
                <div className="mt-1 text-[20px] font-semibold text-text-hi">
                  <NumberRoll
                    value={result.data_issues?.n_used ?? null}
                    decimals={0}
                  />
                </div>
              </div>
            )}

            <div className="rounded-lg border border-line bg-bg-2/60 p-3">
              <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                {result.effect?.name ?? "Method"}
              </div>
              <div className="mt-1 text-[20px] font-semibold text-text-hi">
                {result.effect ? (
                  <NumberRoll value={result.effect.value} decimals={4} />
                ) : (
                  <span className="font-mono text-[15px] text-text-hi">
                    {result.method}
                  </span>
                )}
              </div>
            </div>
          </div>

          {resamplingStats.length > 0 && (
            <div
              className="flex flex-wrap items-center gap-1.5"
              data-testid="resampling-chips"
            >
              {resamplingStats.map((s) => (
                <span
                  key={s.name}
                  className="rounded border border-dashed border-unknown/55 bg-bg-2/50 px-1.5 py-0.5 font-mono text-[10px] text-unknown"
                >
                  {s.note} · {s.name}{" "}
                  {typeof s.value === "number" ? s.value.toFixed(4) : s.value}
                </span>
              ))}
              <span className="font-mono text-[10px] text-text-lo">
                exploratory — not counted as a session test
              </span>
            </div>
          )}
        </div>
      )}

      {tab === "visual" && (
        <CompareGroups result={result} ghostResult={ghostResult} embedded />
      )}

      {tab === "technical" && (
        <div className="space-y-4 text-[12px]">
          {!isMock && interpretation && (
            <div className="rounded-lg border border-line bg-bg-0/70 p-3 space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
                Interpretation
              </div>
              <InterpretationText state={interpretation} field="technical" />
              {interpretation.status === "ready" &&
                interpretation.data.caveats.length > 0 && (
                  <ul className="space-y-1 text-[12px] text-text-mid">
                    {interpretation.data.caveats.map((c) => (
                      <li key={c} className="flex gap-2">
                        <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-warn" />
                        <span>{c}</span>
                      </li>
                    ))}
                  </ul>
                )}
            </div>
          )}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="rounded-lg border border-line bg-bg-0/70 p-3 space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
                Test Specification
              </div>
              <dl className="grid grid-cols-2 gap-y-1.5 font-mono text-[11px]">
                <dt className="text-text-mid">Method</dt>
                <dd className="text-right text-text-hi">{result.method}</dd>
                <dt className="text-text-mid">Sampling</dt>
                <dd className="text-right text-text-hi">
                  {result.design.sampling}
                </dd>
                <dt className="text-text-mid">Null hypothesis</dt>
                <dd className="text-right text-text-hi">
                  {result.test?.null_hypothesis ?? "—"}
                </dd>
                <dt className="text-text-mid">Alternative</dt>
                <dd className="text-right text-text-hi">
                  {result.test?.alternative ?? "—"}
                </dd>
                <dt className="text-text-mid">Statistic</dt>
                <dd className="text-right font-mono-num text-text-hi">
                  {formatNum(result.test?.statistic, 4)}
                </dd>
                <dt className="text-text-mid">Degrees of freedom</dt>
                <dd className="text-right font-mono-num text-text-hi">
                  {formatNum(result.test?.df, 4)}
                </dd>
                <dt className="text-text-mid">Raw p / Adj p (BH)</dt>
                <dd className="text-right font-mono-num text-text-hi">
                  {formatP(result.test?.p)} / {formatP(adjustedP)}
                </dd>
              </dl>
            </div>

            <div className="rounded-lg border border-line bg-bg-0/70 p-3 space-y-2">
              <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
                Parameters &amp; Reference
              </div>
              <dl className="grid grid-cols-2 gap-y-1.5 font-mono text-[11px]">
                {Object.entries(result.params).map(([key, p]) => (
                  <div key={key} className="contents">
                    <dt className="text-text-mid">{key}</dt>
                    <dd className="text-right font-mono-num text-text-hi">
                      {String(p.value)}
                    </dd>
                  </div>
                ))}
                <dt className="text-text-mid">Hypothesis ID</dt>
                <dd
                  className="text-right text-text-lo truncate"
                  title={result.test?.hypothesis_id}
                >
                  {result.test?.hypothesis_id ?? "—"}
                </dd>
                <dt className="text-text-mid">Code</dt>
                <dd className="text-right text-run-a truncate">
                  {result.provenance.code}
                </dd>
              </dl>
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-line bg-bg-0/70">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-line bg-bg-2/70 font-mono text-[10px] uppercase text-text-lo">
                <tr>
                  <th className="px-3 py-2 font-medium">Assumption</th>
                  <th className="px-3 py-2 font-medium">State</th>
                  <th className="px-3 py-2 font-medium">Detail</th>
                  <th className="px-3 py-2 font-medium">Consequence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {result.assumptions.map((a) => (
                  <tr key={a.check}>
                    <td className="px-3 py-2 font-medium text-text-hi">
                      {a.check}
                    </td>
                    <td className="px-3 py-2 font-mono">
                      {a.passed === true ? (
                        <span className="inline-flex items-center gap-1 text-ok">
                          <Check className="h-3 w-3" /> ok
                        </span>
                      ) : a.passed === false ? (
                        <span className="inline-flex items-center gap-1 text-warn">
                          <AlertTriangle className="h-3 w-3" /> warn
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-unknown">
                          <HelpCircle className="h-3 w-3" /> unknown
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-text-mid">{a.detail}</td>
                    <td className="px-3 py-2 text-text-lo">{a.consequence}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </CardShell>
  );
}

function InterpretationText({
  state,
  field,
}: {
  state: InterpretationState | null;
  field: "tldr" | "technical";
}) {
  if (!state) {
    return (
      <p className="text-[14px] leading-relaxed text-text-mid">
        Values are read directly from the backend Result.
      </p>
    );
  }
  if (state.status === "loading") {
    return <ProgressLabel stages={SUMMARY_STAGES} />;
  }
  if (state.status === "unavailable") {
    return (
      <p className="font-mono text-[12px] text-text-lo">
        interpretation unavailable
      </p>
    );
  }
  return (
    <div className="space-y-1">
      <p
        className={
          field === "tldr"
            ? "text-[15px] leading-relaxed text-text-hi"
            : "text-[12px] leading-relaxed text-text-mid"
        }
      >
        {state.data[field]}
      </p>
      {state.data.warning && field === "tldr" && (
        <span className="inline-flex items-center gap-1 font-mono text-[10px] text-warn">
          <AlertTriangle className="h-3 w-3" />
          unsupported sentences were removed
        </span>
      )}
    </div>
  );
}
