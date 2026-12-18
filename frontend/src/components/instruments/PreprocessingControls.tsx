"use client";

import { useMemo } from "react";
import { Plus, X } from "lucide-react";
import type {
  FilterOp,
  OutlierMethod,
  Preprocessing,
  PreprocessingStep,
  PreprocessingSupport,
  TransformFn,
} from "@/types/result";
import {
  FILTER_OPS,
  OUTLIER_BOUNDS,
  OUTLIER_METHODS,
  RESAMPLE_BOUNDS,
  TRANSFORM_FNS,
} from "@/lib/preprocessing";

interface PreprocessingControlsProps {
  value: Preprocessing;
  onChange: (pp: Preprocessing) => void;
  support: PreprocessingSupport;
  /** Dataset columns for filter/transform builders. */
  columns: string[] | null;
  numericColumns: string[] | null;
  /** Field path → reason, from a 422 (backend or sim validation). */
  errors: Record<string, string>;
  /** Row accounting for the live "n dropped" readout. */
  steps: PreprocessingStep[] | null;
  /** True when steps are computed live (sim); false when from the last rerun. */
  stepsLive: boolean;
  isRerunning?: boolean;
  simulated?: boolean;
}

function SectionLabel({
  children,
  right,
}: {
  children: React.ReactNode;
  right?: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between">
      <span className="font-mono text-[11px] text-text-mid">{children}</span>
      {right}
    </div>
  );
}

function ErrorNote({ msg, testId }: { msg: string; testId?: string }) {
  return (
    <div
      data-testid={testId ?? "pp-error"}
      className="rounded-md border border-fail/45 bg-fail/10 px-2 py-1 font-mono text-[11px] text-fail"
    >
      {msg}
    </div>
  );
}

function Toggle({
  on,
  onClick,
  testId,
  label,
}: {
  on: boolean;
  onClick: () => void;
  testId: string;
  label: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId}
      aria-pressed={on}
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-md border px-2 py-1 font-mono text-[11px] transition-colors ${
        on
          ? "border-accent/55 bg-accent/10 text-accent"
          : "border-line bg-bg-0 text-text-mid hover:text-text-hi"
      }`}
    >
      <span
        className={`h-2 w-2 rounded-full ${on ? "bg-accent" : "bg-text-lo"}`}
      />
      {label}
    </button>
  );
}

const selectClass =
  "rounded-md border border-line bg-bg-2 px-1.5 py-1 font-mono text-[11px] text-text-hi focus:border-accent focus:outline-none";

export function PreprocessingControls({
  value,
  onChange,
  support,
  columns,
  numericColumns,
  errors,
  steps,
  stepsLive,
  isRerunning = false,
  simulated = false,
}: PreprocessingControlsProps) {
  const outlierDropped = useMemo(() => {
    if (!steps) return null;
    let dropped = 0;
    for (const s of steps) {
      if (s.step.startsWith("outliers")) dropped += s.n_before - s.n_after;
    }
    return dropped;
  }, [steps]);

  const pipelineSummary = useMemo(() => {
    if (!steps || steps.length === 0) return null;
    const first = steps[0];
    const last = steps[steps.length - 1];
    return { from: first.n_before, to: last.n_after };
  }, [steps]);

  const setFilters = (filters: Preprocessing["filters"]) =>
    onChange({ ...value, filters });
  const bounds = OUTLIER_BOUNDS[value.outliers?.method ?? "iqr"];

  // Map transform error keys (transforms.N / transforms.N.column) onto the
  // column rows so the reason lands on the control that caused it.
  const transformErrorsByColumn = useMemo(() => {
    const byColumn: Record<string, string> = {};
    for (const [key, msg] of Object.entries(errors)) {
      const m = /^transforms\.(\d+)(\.column)?$/.exec(key);
      if (!m) continue;
      const t = value.transforms[Number(m[1])];
      if (t) byColumn[t.column] = msg;
    }
    return byColumn;
  }, [errors, value.transforms]);

  return (
    <div className="space-y-4 border-t border-line pt-3.5">
      <div className="flex items-center justify-between">
        <span className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
          preprocessing
        </span>
        {pipelineSummary && (
          <span
            className="font-mono-num text-[11px] text-text-mid"
            data-testid="pp-pipeline"
            title="Rows entering the pipeline → rows used"
          >
            {pipelineSummary.from} → {pipelineSummary.to} rows
          </span>
        )}
      </div>

      {simulated && (
        <p className="rounded-md border border-run-a/35 bg-run-a/5 px-2 py-1.5 font-mono text-[10px] leading-snug text-run-a">
          computed by the frontend simulator (deterministic, seeded) until the
          backend preprocessing contract lands
        </p>
      )}

      {errors.preprocessing && <ErrorNote msg={errors.preprocessing} />}

      {/* Filters ---------------------------------------------------------- */}
      {support.filters && (
        <div className="space-y-1.5">
          <SectionLabel
            right={
              <button
                type="button"
                data-testid="pp-add-filter"
                onClick={() => {
                  const col = numericColumns?.[0] ?? columns?.[0] ?? "";
                  setFilters([
                    ...value.filters,
                    { column: col, op: "==", value: "" },
                  ]);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-line bg-bg-2 px-1.5 py-0.5 font-mono text-[10px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent"
              >
                <Plus className="h-3 w-3" /> add filter
              </button>
            }
          >
            filters
          </SectionLabel>

          {value.filters.length === 0 && (
            <p className="font-mono text-[11px] text-text-lo">
              none — all rows pass
            </p>
          )}

          {value.filters.map((f, i) => (
            <div key={i} className="space-y-1">
              <div className="flex items-center gap-1">
                <select
                  data-testid={`pp-filter-column-${i}`}
                  value={f.column}
                  onChange={(e) => {
                    const next = [...value.filters];
                    next[i] = { ...f, column: e.target.value };
                    setFilters(next);
                  }}
                  className={`${selectClass} min-w-0 flex-1`}
                >
                  {(columns ?? []).map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <select
                  data-testid={`pp-filter-op-${i}`}
                  value={f.op}
                  onChange={(e) => {
                    const next = [...value.filters];
                    next[i] = { ...f, op: e.target.value as FilterOp };
                    setFilters(next);
                  }}
                  className={selectClass}
                >
                  {FILTER_OPS.map((op) => (
                    <option key={op} value={op}>
                      {op}
                    </option>
                  ))}
                </select>
                <input
                  data-testid={`pp-filter-value-${i}`}
                  value={f.value}
                  placeholder={f.op === "in" ? "a, b, c" : "value"}
                  onChange={(e) => {
                    const next = [...value.filters];
                    next[i] = { ...f, value: e.target.value };
                    setFilters(next);
                  }}
                  className={`${selectClass} w-[74px]`}
                />
                <button
                  type="button"
                  data-testid={`pp-filter-remove-${i}`}
                  aria-label="Remove filter"
                  onClick={() =>
                    setFilters(value.filters.filter((_, j) => j !== i))
                  }
                  className="rounded-md border border-line bg-bg-2 p-1 text-text-lo transition-colors hover:border-fail/60 hover:text-fail"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
              {(errors[`filters.${i}.column`] || errors[`filters.${i}.value`]) && (
                <ErrorNote
                  testId={`pp-error-filters-${i}`}
                  msg={errors[`filters.${i}.column`] ?? errors[`filters.${i}.value`]}
                />
              )}
            </div>
          ))}
          {errors.filters && !value.filters.some((_, i) => errors[`filters.${i}.column`] || errors[`filters.${i}.value`]) && (
            <ErrorNote msg={errors.filters} />
          )}
        </div>
      )}

      {/* Outliers ---------------------------------------------------------- */}
      {support.outliers && (
        <div className="space-y-1.5">
          <SectionLabel
            right={
              <Toggle
                testId="pp-outliers-enable"
                on={value.outliers !== null}
                label={value.outliers ? "on" : "off"}
                onClick={() =>
                  onChange({
                    ...value,
                    outliers: value.outliers
                      ? null
                      : { method: "iqr", threshold: 1.5, columns: [] },
                  })
                }
              />
            }
          >
            outlier removal
          </SectionLabel>

          {value.outliers && (
            <div className="space-y-2 rounded-lg border border-line bg-bg-0/60 p-2.5">
              <div className="grid grid-flow-col auto-cols-fr gap-1 rounded-lg border border-line bg-bg-0 p-1">
                {OUTLIER_METHODS.map((m) => {
                  const active = value.outliers!.method === m;
                  return (
                    <button
                      key={m}
                      type="button"
                      data-testid={`pp-outlier-method-${m}`}
                      onClick={() =>
                        onChange({
                          ...value,
                          outliers: {
                            ...value.outliers!,
                            method: m as OutlierMethod,
                            threshold: OUTLIER_BOUNDS[m as OutlierMethod].def,
                          },
                        })
                      }
                      className={`rounded-md px-1.5 py-1 font-mono text-[10px] transition-colors ${
                        active
                          ? "bg-accent text-bg-0 font-semibold"
                          : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                      }`}
                    >
                      {m}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center justify-between font-mono-num text-[11px]">
                <span className="text-text-lo">{bounds.min}</span>
                <span className="text-accent font-medium" data-testid="pp-outlier-threshold-value">
                  k = {value.outliers.threshold.toFixed(1)}{" "}
                  <span className="text-text-lo">({bounds.label})</span>
                </span>
                <span className="text-text-lo">{bounds.max}</span>
              </div>
              <input
                data-testid="pp-outlier-threshold"
                type="range"
                min={bounds.min}
                max={bounds.max}
                step={bounds.step}
                value={value.outliers.threshold}
                onChange={(e) =>
                  onChange({
                    ...value,
                    outliers: {
                      ...value.outliers!,
                      threshold: Number(e.target.value),
                    },
                  })
                }
                className="lab-slider w-full"
              />

              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  data-testid="pp-outlier-column-all"
                  onClick={() =>
                    onChange({
                      ...value,
                      outliers: { ...value.outliers!, columns: [] },
                    })
                  }
                  className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                    value.outliers.columns.length === 0
                      ? "border-accent/55 bg-accent/10 text-accent"
                      : "border-line bg-bg-2 text-text-mid hover:text-text-hi"
                  }`}
                >
                  all numeric
                </button>
                {(numericColumns ?? []).map((c) => {
                  const active = value.outliers!.columns.includes(c);
                  return (
                    <button
                      key={c}
                      type="button"
                      data-testid={`pp-outlier-column-${c}`}
                      onClick={() => {
                        const cols = active
                          ? value.outliers!.columns.filter((x) => x !== c)
                          : [...value.outliers!.columns, c];
                        onChange({
                          ...value,
                          outliers: { ...value.outliers!, columns: cols },
                        });
                      }}
                      className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                        active
                          ? "border-accent/55 bg-accent/10 text-accent"
                          : "border-line bg-bg-2 text-text-mid hover:text-text-hi"
                      }`}
                    >
                      {c}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center justify-between font-mono text-[11px]">
                <span className="text-text-mid" data-testid="pp-n-dropped">
                  n dropped:{" "}
                  <span className="font-mono-num text-text-hi">
                    {outlierDropped === null
                      ? isRerunning
                        ? "…"
                        : "—"
                      : outlierDropped}
                  </span>
                </span>
                <span className="text-[10px] text-text-lo">
                  {stepsLive ? "live" : "from last rerun"}
                </span>
              </div>

              {errors["outliers.threshold"] && (
                <ErrorNote
                  testId="pp-error-outliers"
                  msg={errors["outliers.threshold"]}
                />
              )}
              {errors["outliers.columns"] && (
                <ErrorNote msg={errors["outliers.columns"]} />
              )}
            </div>
          )}
        </div>
      )}

      {/* Transforms --------------------------------------------------------- */}
      {support.transforms && (numericColumns?.length ?? 0) > 0 && (
        <div className="space-y-1.5">
          <SectionLabel>transforms</SectionLabel>
          <div className="space-y-1.5">
            {numericColumns!.map((col) => {
              const idx = value.transforms.findIndex((t) => t.column === col);
              const on = idx >= 0;
              const fn: TransformFn = on ? value.transforms[idx].fn : "log";
              const err = transformErrorsByColumn[col];
              return (
                <div key={col} className="space-y-1">
                  <div className="flex items-center gap-1.5">
                    <Toggle
                      testId={`pp-transform-enable-${col}`}
                      on={on}
                      label={col}
                      onClick={() => {
                        const next: Preprocessing["transforms"] = on
                          ? value.transforms.filter((t) => t.column !== col)
                          : [...value.transforms, { column: col, fn: "log" }];
                        onChange({ ...value, transforms: next });
                      }}
                    />
                    {on && (
                      <select
                        data-testid={`pp-transform-fn-${col}`}
                        value={fn}
                        onChange={(e) => {
                          const next = [...value.transforms];
                          next[idx] = {
                            column: col,
                            fn: e.target.value as TransformFn,
                          };
                          onChange({ ...value, transforms: next });
                        }}
                        className={selectClass}
                      >
                        {TRANSFORM_FNS.map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </select>
                    )}
                  </div>
                  {err && <ErrorNote testId={`pp-error-transform-${col}`} msg={err} />}
                </div>
              );
            })}
          </div>
          {errors.transforms && (
            <ErrorNote msg={errors.transforms} />
          )}
        </div>
      )}

      {/* Resampling ---------------------------------------------------------- */}
      {support.resampling && (
        <div className="space-y-1.5">
          <SectionLabel
            right={
              <Toggle
                testId="pp-resampling-enable"
                on={value.resampling !== null}
                label={value.resampling ? "on" : "off"}
                onClick={() =>
                  onChange({
                    ...value,
                    resampling: value.resampling
                      ? null
                      : {
                          kind: "bootstrap",
                          n_resamples: RESAMPLE_BOUNDS.def,
                          seed: 42,
                        },
                  })
                }
              />
            }
          >
            resampling
          </SectionLabel>

          {value.resampling && (
            <div className="space-y-2 rounded-lg border border-dashed border-unknown/50 bg-bg-0/60 p-2.5">
              <div className="grid grid-flow-col auto-cols-fr gap-1 rounded-lg border border-line bg-bg-0 p-1">
                {(["bootstrap", "permutation"] as const).map((kind) => {
                  const active = value.resampling!.kind === kind;
                  return (
                    <button
                      key={kind}
                      type="button"
                      data-testid={`pp-resampling-kind-${kind}`}
                      onClick={() =>
                        onChange({
                          ...value,
                          resampling: { ...value.resampling!, kind },
                        })
                      }
                      className={`rounded-md px-1.5 py-1 font-mono text-[10px] transition-colors ${
                        active
                          ? "bg-accent text-bg-0 font-semibold"
                          : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                      }`}
                    >
                      {kind}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center justify-between font-mono-num text-[11px]">
                <span className="text-text-lo">{RESAMPLE_BOUNDS.min}</span>
                <span className="text-accent font-medium" data-testid="pp-resampling-n-value">
                  {value.resampling.n_resamples} resamples
                </span>
                <span className="text-text-lo">{RESAMPLE_BOUNDS.max}</span>
              </div>
              <input
                data-testid="pp-resampling-n"
                type="range"
                min={RESAMPLE_BOUNDS.min}
                max={RESAMPLE_BOUNDS.max}
                step={RESAMPLE_BOUNDS.step}
                value={value.resampling.n_resamples}
                onChange={(e) =>
                  onChange({
                    ...value,
                    resampling: {
                      ...value.resampling!,
                      n_resamples: Number(e.target.value),
                    },
                  })
                }
                className="lab-slider w-full"
              />

              <div className="flex items-center gap-1.5">
                <label
                  htmlFor="pp-resampling-seed"
                  className="font-mono text-[11px] text-text-mid"
                >
                  seed
                </label>
                <input
                  id="pp-resampling-seed"
                  data-testid="pp-resampling-seed"
                  type="number"
                  min={0}
                  step={1}
                  value={value.resampling.seed ?? ""}
                  placeholder="random"
                  onChange={(e) => {
                    const raw = e.target.value;
                    onChange({
                      ...value,
                      resampling: {
                        ...value.resampling!,
                        seed: raw === "" ? null : Number(raw),
                      },
                    });
                  }}
                  className={`${selectClass} w-[90px]`}
                />
              </div>

              {(errors["resampling.kind"] ||
                errors["resampling.n_resamples"] ||
                errors["resampling.seed"]) && (
                <ErrorNote
                  testId="pp-error-resampling"
                  msg={
                    errors["resampling.kind"] ??
                    errors["resampling.n_resamples"] ??
                    errors["resampling.seed"]
                  }
                />
              )}
              {errors.resampling && (
                <ErrorNote msg={errors.resampling} />
              )}

              <p className="font-mono text-[10px] leading-snug text-unknown">
                ? exploratory — bootstrap/permutation runs never count as
                session tests
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}