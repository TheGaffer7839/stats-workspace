"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronRight,
  HelpCircle,
  ShieldAlert,
  X,
} from "lucide-react";
import type {
  Assumption,
  IntegritySnapshot,
  Result,
} from "@/types/result";
import { formatP } from "@/lib/format";
import { isExploratoryRun } from "@/lib/sim";

interface IntegrityRailProps {
  result: Result | null;
  runs: Result[];
  integrity: IntegritySnapshot;
  isMock: boolean;
  onOpenProvenance: () => void;
  onSelectAlternative?: (method: string) => void;
}

function AssumptionChip({ assumption }: { assumption: Assumption }) {
  const [expanded, setExpanded] = useState(false);

  const state =
    assumption.passed === true
      ? "ok"
      : assumption.passed === false
        ? "warn"
        : "unknown";

  const styleMap = {
    ok: "border border-ok/35 bg-ok/5 text-ok",
    warn: "border border-warn/45 bg-warn/10 text-warn",
    unknown: "border border-dashed border-unknown/55 bg-bg-2/50 text-unknown",
  } as const;

  const glyph =
    state === "ok" ? (
      <Check className="h-3.5 w-3.5 shrink-0" />
    ) : state === "warn" ? (
      <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
    ) : (
      <HelpCircle className="h-3.5 w-3.5 shrink-0" />
    );

  return (
    <div className="space-y-1">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        title={`${assumption.detail} — ${assumption.consequence}`}
        className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] transition-colors hover:bg-bg-2 ${styleMap[state]}`}
      >
        <span className="flex items-center gap-1.5 min-w-0">
          {glyph}
          <span className="truncate font-medium text-text-hi">
            {assumption.check}
          </span>
        </span>
        <span className="font-mono text-[10px] uppercase tracking-wider shrink-0">
          {state === "ok" ? "✓ ok" : state === "warn" ? "! warn" : "? unknown"}
        </span>
      </button>

      {expanded && (
        <div className="rounded-md border border-line bg-bg-0/80 px-2.5 py-2 text-[11px] leading-relaxed text-text-mid">
          <p>{assumption.detail}</p>
          <p className="mt-1 text-text-lo">
            Consequence: {assumption.consequence}
          </p>
        </div>
      )}
    </div>
  );
}

export function IntegrityRail({
  result,
  runs,
  integrity,
  isMock,
  onOpenProvenance,
  onSelectAlternative,
}: IntegrityRailProps) {
  const [correctionMode, setCorrectionMode] = useState<"bh" | "bonferroni">(
    "bh"
  );

  const testCount = integrity.session_test_count;
  const familyN = integrity.family_n;
  const revision = integrity.correction_revision;

  // Exploratory runs (bootstrap/permutation, sweeps) are never counted as
  // tests. The snapshot's exploratory_count is authoritative when present;
  // fall back to scanning the session's runs.
  const exploratoryRuns = runs.filter(isExploratoryRun);
  const exploratoryCount =
    integrity.exploratory_count ?? exploratoryRuns.length;

  const dataIssues = result?.data_issues;
  const missingEntries = dataIssues
    ? Object.entries(dataIssues.missing_by_column)
    : [];

  return (
    <aside className="flex w-[300px] shrink-0 flex-col border-l border-line bg-bg-1/85 overflow-y-auto">
      <div className="flex items-center justify-between border-b border-line px-3.5 py-2.5">
        <span className="font-mono text-[11px] font-medium uppercase tracking-wider text-text-lo">
          Integrity Rail
        </span>
        <span className="font-mono text-[10px] text-text-lo">
          {isMock ? "MOCK · HONESTY LAYER" : "LIVE · HONESTY LAYER"}
        </span>
      </div>

      {/* 1. Test Counter */}
      <section className="border-b border-line p-3.5 space-y-2">
        <div className="flex items-baseline justify-between gap-2">
          <div>
            <div className="text-[11px] uppercase tracking-wider text-text-mid">
              Tests in session
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-text-lo">
              family {integrity.family_id.slice(0, 8)} ·{" "}
              {correctionMode.toUpperCase()} · rev {revision}
            </div>
          </div>
          <div
            key={testCount}
            data-testid="session-test-count"
            className="animate-warn-flash flex items-center justify-center rounded-lg border border-line bg-bg-2 px-3 py-1.5 font-mono-num text-[24px] font-semibold leading-none text-text-hi"
          >
            {testCount}
          </div>
        </div>
        <p className="text-[11px] leading-snug text-text-lo">
          Confirmed inferential tests in this session ({familyN} in family).
          Exploratory runs are listed below and never counted.
        </p>
      </section>

      {/* 1b. Exploratory — not counted */}
      <section className="border-b border-line p-3.5 space-y-2">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            Exploratory
          </span>
          <span
            className="rounded border border-dashed border-unknown/55 bg-bg-2/50 px-1.5 py-0.5 font-mono-num text-[11px] text-unknown"
            data-testid="exploratory-count"
            title="Bootstrap/permutation runs and sweep points. Excluded from multiplicity correction."
          >
            {exploratoryCount} not counted
          </span>
        </div>
        {exploratoryRuns.length === 0 ? (
          <p className="text-[11px] leading-snug text-text-lo">
            No exploratory runs yet. Bootstrap/permutation reruns and sweeps
            land here instead of the multiplicity table.
          </p>
        ) : (
          <div className="space-y-1.5">
            <div className="flex flex-wrap gap-1.5">
              {exploratoryRuns.map((run) => {
                const note =
                  run.stats.find(
                    (s) => s.note === "bootstrap" || s.note === "permutation"
                  )?.note ?? "exploratory";
                return (
                  <span
                    key={run.id}
                    className="rounded border border-dashed border-unknown/50 bg-bg-2/40 px-1.5 py-0.5 font-mono text-[10px] text-unknown"
                    title={`${run.method} · ${run.id}`}
                  >
                    {run.method} · {run.id.slice(0, 8)} · {note}
                  </span>
                );
              })}
            </div>
            <p className="text-[11px] leading-snug text-text-lo">
              Adaptive exploration is exploratory — it does not enter the
              family, and sweep points never create hypotheses.
            </p>
          </div>
        )}
      </section>

      {/* 2. Family Table */}
      <section className="border-b border-line p-3.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            Multiplicity Table
          </span>
          <div className="inline-flex rounded-md border border-line bg-bg-0 p-0.5 font-mono text-[10px]">
            <button
              type="button"
              onClick={() => setCorrectionMode("bh")}
              className={`rounded px-1.5 py-0.5 transition-colors ${
                correctionMode === "bh"
                  ? "bg-bg-2 text-accent"
                  : "text-text-lo hover:text-text-mid"
              }`}
            >
              BH
            </button>
            <button
              type="button"
              onClick={() => setCorrectionMode("bonferroni")}
              className={`rounded px-1.5 py-0.5 transition-colors ${
                correctionMode === "bonferroni"
                  ? "bg-bg-2 text-accent"
                  : "text-text-lo hover:text-text-mid"
              }`}
            >
              Bonf
            </button>
          </div>
        </div>

        {integrity.tests.length === 0 ? (
          <div className="rounded-md border border-line bg-bg-0/60 px-2.5 py-2 text-[11px] text-text-lo">
            No inferential tests recorded yet.
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-line bg-bg-0/60">
            <table className="w-full text-left font-mono-num text-[11px]">
              <thead className="border-b border-line bg-bg-2/70 text-[10px] uppercase text-text-lo">
                <tr>
                  <th className="px-2 py-1.5 font-medium">Hyp</th>
                  <th className="px-2 py-1.5 font-medium text-right">Raw p</th>
                  <th className="px-2 py-1.5 font-medium text-right">
                    Adj ({correctionMode === "bh" ? "BH" : "Bonf"})
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {integrity.tests.map((entry) => {
                  const adj =
                    correctionMode === "bh" ? entry.bh : entry.bonferroni;
                  const matchingRun = runs.find((r) => r.id === entry.run_id);
                  const isCurrentHyp =
                    result?.test?.hypothesis_id === entry.hypothesis_id;
                  const displayLabel =
                    entry.label ??
                    (matchingRun
                      ? `${matchingRun.method} · ${matchingRun.id.slice(0, 6)}`
                      : entry.hypothesis_id.slice(0, 8));

                  return (
                    <tr
                      key={`${entry.hypothesis_id}-${revision}`}
                      className={`${isCurrentHyp ? "bg-run-a/5" : ""} ${
                        revision > 1 ? "animate-warn-flash" : ""
                      }`}
                    >
                      <td className="px-2 py-1.5 text-text-hi">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                              isCurrentHyp ? "bg-run-a" : "bg-run-b"
                            }`}
                          />
                          <span
                            className="truncate max-w-[110px]"
                            title={entry.hypothesis_id}
                          >
                            {displayLabel}
                          </span>
                        </div>
                      </td>
                      <td className="px-2 py-1.5 text-right text-text-mid">
                        {formatP(entry.p)}
                      </td>
                      <td className="px-2 py-1.5 text-right font-medium text-text-hi">
                        {formatP(adj)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 3. Assumptions */}
      <section className="border-b border-line p-3.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            Assumptions
          </span>
          <span className="font-mono-num text-[11px] text-text-lo">
            {result ? `${result.assumptions.length} checks` : "0 checks"}
          </span>
        </div>

        {result ? (
          <>
            <div className="space-y-1.5">
              {result.assumptions.map((a) => (
                <AssumptionChip key={a.check} assumption={a} />
              ))}
            </div>

            <p className="text-[11px] leading-snug text-text-lo">
              A failed check never switches the method automatically.
            </p>

            {result.alternatives.filter((a) => a.compatible_with_design)
              .length > 0 && (
              <div className="space-y-1 pt-1">
                <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                  Compatible alternatives
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {result.alternatives
                    .filter((a) => a.compatible_with_design)
                    .map((alt) => (
                      <button
                        key={alt.method}
                        type="button"
                        onClick={() => onSelectAlternative?.(alt.method)}
                        title={alt.why}
                        className="rounded-md border border-line bg-bg-2/70 px-2 py-1 font-mono text-[11px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent"
                      >
                        {alt.method}
                      </button>
                    ))}
                </div>
              </div>
            )}
          </>
        ) : (
          <p className="text-[11px] text-text-lo">
            Run an analysis to inspect assumption checks.
          </p>
        )}
      </section>

      {/* 4. Data Issues */}
      <section className="border-b border-line p-3.5 space-y-2">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            Data Issues
          </span>
          {dataIssues && (
            <span className="font-mono-num text-[11px] text-text-hi">
              {dataIssues.n_input} → {dataIssues.n_used} ({dataIssues.n_dropped}{" "}
              dropped)
            </span>
          )}
        </div>

        {dataIssues ? (
          <>
            <div className="text-[11px] text-text-lo">{dataIssues.policy}</div>
            {dataIssues.steps && dataIssues.steps.length > 0 && (
              <div className="space-y-1 pt-1" data-testid="data-issue-steps">
                <div className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
                  Pipeline steps
                </div>
                {dataIssues.steps.map((s, i) => (
                  <div
                    key={`${s.step}-${i}`}
                    className="flex items-center justify-between gap-2 font-mono text-[11px]"
                  >
                    <span className="truncate text-text-mid" title={s.step}>
                      {s.step}
                    </span>
                    <span className="shrink-0 font-mono-num text-text-lo">
                      {s.n_before} → {s.n_after}
                    </span>
                  </div>
                ))}
              </div>
            )}
            <div className="space-y-1.5 pt-0.5">
              {missingEntries.map(([col, missing]) => {
                const ratio =
                  dataIssues.n_input > 0 ? missing / dataIssues.n_input : 0;
                return (
                  <div key={col} className="space-y-1">
                    <div className="flex items-center justify-between font-mono text-[11px]">
                      <span className="text-text-mid">{col}</span>
                      <span className="font-mono-num text-text-lo">
                        {missing} missing
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-bg-2">
                      <div
                        className={`h-full rounded-full ${
                          missing > 0 ? "bg-warn" : "bg-ok/60"
                        }`}
                        style={{
                          width: `${Math.max(
                            ratio * 100,
                            missing > 0 ? 8 : 100
                          )}%`,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
            {dataIssues.warnings.length > 0 && (
              <div className="rounded-md border border-warn/40 bg-warn/10 p-2 text-[11px] text-warn">
                {dataIssues.warnings.map((w) => (
                  <div key={w} className="flex items-start gap-1.5">
                    <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>{w}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <div className="flex items-center gap-1.5 text-[11px] text-text-lo">
            <X className="h-3.5 w-3.5" /> No dataset diagnostics yet.
          </div>
        )}
      </section>

      {/* 5. Provenance Link */}
      <div className="p-3.5 mt-auto">
        <button
          type="button"
          disabled={!result}
          onClick={onOpenProvenance}
          className="flex w-full items-center justify-between rounded-lg border border-line bg-bg-2 px-3 py-2 font-mono text-[12px] text-text-hi transition-colors hover:border-accent/60 hover:text-accent disabled:cursor-not-allowed disabled:opacity-45"
        >
          <span>Provenance &amp; Audit</span>
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </aside>
  );
}
