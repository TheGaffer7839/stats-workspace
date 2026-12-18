"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, GitCompare, Lock, RotateCw } from "lucide-react";
import type {
  Param,
  Preprocessing,
  PreprocessingStep,
  PreprocessingSupport,
  Result,
  Scalar,
} from "@/types/result";
import type { MethodSpec, MethodParamSpec } from "@/types/plan";
import { CardShell } from "./CardShell";
import {
  PreprocessingControls,
} from "./PreprocessingControls";
import { isSimulatedRun } from "@/lib/sim";

interface ParamsPanelProps {
  result: Result;
  isMock?: boolean;
  isRerunning?: boolean;
  isPinnedCompare?: boolean;
  index?: number;
  controlledValues?: Partial<Record<string, Scalar>>;
  onParamChange?: (
    key: string,
    value: Scalar,
    allDraft: Record<string, Scalar>
  ) => void;
  onRerun: (
    changedParams: Record<string, Scalar>,
    preprocessing?: Preprocessing
  ) => void;
  onPinCompare: () => void;
  /** GET /methods entry for result.method — drives control ranges/choices. */
  methodSpec?: MethodSpec | null;
  preprocessing?: Preprocessing;
  onPreprocessingChange?: (pp: Preprocessing) => void;
  preprocessingSupport?: PreprocessingSupport | null;
  preprocessingErrors?: Record<string, string>;
  preprocessingSteps?: PreprocessingStep[] | null;
  preprocessingStepsLive?: boolean;
  datasetColumns?: string[] | null;
  numericDatasetColumns?: string[] | null;
}

/** Merge the registry params schema over the run's own Param metadata. */
function effectiveParam(
  key: string,
  param: Param,
  spec?: MethodParamSpec
): Param {
  if (!spec) return param;
  return {
    ...param,
    min: param.min ?? spec.min,
    max: param.max ?? spec.max,
    choices: param.choices ?? spec.choices,
    step: param.step ?? spec.step,
  };
}

export function ParamsPanel({
  result,
  isMock = false,
  isRerunning = false,
  isPinnedCompare = false,
  index = 2,
  controlledValues,
  onParamChange,
  onRerun,
  onPinCompare,
  methodSpec = null,
  preprocessing,
  onPreprocessingChange,
  preprocessingSupport = null,
  preprocessingErrors,
  preprocessingSteps = null,
  preprocessingStepsLive = false,
  datasetColumns = null,
  numericDatasetColumns = null,
}: ParamsPanelProps) {
  const [draft, setDraft] = useState<Record<string, Scalar>>(() => {
    const init: Record<string, Scalar> = {};
    for (const [k, p] of Object.entries(result.params)) {
      init[k] = controlledValues?.[k] ?? p.value;
    }
    return init;
  });

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Latest values at debounce-fire time (state updates are async). Synced in
  // an effect — refs must not be written during render.
  const draftRef = useRef(draft);
  const controlledRef = useRef(controlledValues);

  useEffect(() => {
    draftRef.current = draft;
    controlledRef.current = controlledValues;
  });

  useEffect(() => {
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  const mergedDraft: Record<string, Scalar> = { ...draft };
  if (controlledValues) {
    for (const [k, v] of Object.entries(controlledValues)) {
      if (v !== undefined) mergedDraft[k] = v;
    }
  }

  const scheduleRerun = (nextDraft: Record<string, Scalar>) => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      onRerun(nextDraft, preprocessing);
    }, 250);
  };

  const updateField = (key: string, val: Scalar) => {
    const nextDraft = { ...mergedDraft, [key]: val };
    setDraft(nextDraft);
    if (onParamChange) {
      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => {
        onParamChange(key, val, nextDraft);
      }, 180);
    } else {
      scheduleRerun(nextDraft);
    }
  };

  const handlePreprocessingChange = (pp: Preprocessing) => {
    onPreprocessingChange?.(pp);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      const latest: Record<string, Scalar> = { ...draftRef.current };
      if (controlledRef.current) {
        for (const [k, v] of Object.entries(controlledRef.current)) {
          if (v !== undefined) latest[k] = v;
        }
      }
      onRerun(latest, pp);
    }, 250);
  };

  const hasGroupSwap =
    "group_a" in result.params &&
    "group_b" in result.params &&
    mergedDraft.group_a !== undefined &&
    mergedDraft.group_b !== undefined;

  const swapGroups = () => {
    if (!hasGroupSwap) return;
    const nextDraft = {
      ...mergedDraft,
      group_a: mergedDraft.group_b,
      group_b: mergedDraft.group_a,
    };
    setDraft(nextDraft);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (onParamChange) {
      onParamChange("swap_groups", String(nextDraft.group_a), nextDraft);
    } else {
      onRerun(nextDraft);
    }
  };

  const groupLabels = (result.design.groups ?? []).map((g) => g.label);

  const renderControl = (key: string, rawParam: Param) => {
    const param = effectiveParam(key, rawParam, methodSpec?.params_schema?.[key]);
    const currentValue = mergedDraft[key] ?? param.value;

    if (!param.editable) {
      return (
        <div className="flex items-center justify-between rounded-md border border-line bg-bg-0/60 px-2.5 py-1.5 font-mono text-[12px] text-text-lo">
          <span>{String(currentValue)}</span>
          <Lock className="h-3 w-3 opacity-70" aria-label="Read-only parameter" />
        </div>
      );
    }

    if ((key === "group_a" || key === "group_b") && groupLabels.length === 2) {
      return (
        <select
          value={String(currentValue)}
          onChange={(e) => {
            const picked = e.target.value;
            const other = groupLabels.find((l) => l !== picked) ?? picked;
            const nextDraft =
              key === "group_a"
                ? { ...mergedDraft, group_a: picked, group_b: other }
                : { ...mergedDraft, group_b: picked, group_a: other };
            setDraft(nextDraft);
            if (onParamChange) {
              onParamChange(key, picked, nextDraft);
            } else {
              scheduleRerun(nextDraft);
            }
          }}
          className="w-full rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[12px] text-text-hi focus:border-accent focus:outline-none"
        >
          {groupLabels.map((lbl) => (
            <option key={lbl} value={lbl}>
              {lbl}
            </option>
          ))}
        </select>
      );
    }

    if (param.choices && param.choices.length > 0) {
      return (
        <div className="grid grid-flow-col auto-cols-fr gap-1 rounded-lg border border-line bg-bg-0 p-1">
          {param.choices.map((choice) => {
            const active = currentValue === choice;
            const label =
              typeof choice === "number" && choice > 0 && choice < 1
                ? `${Math.round(choice * 100)}%`
                : String(choice);
            return (
              <button
                key={String(choice)}
                type="button"
                onClick={() => updateField(key, choice)}
                className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${
                  active
                    ? "bg-accent text-bg-0 font-semibold"
                    : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>
      );
    }

    if (
      param.type === "number" &&
      typeof param.min === "number" &&
      typeof param.max === "number"
    ) {
      const presets =
        key === "confidence_level" ? [0.9, 0.95, 0.99] : undefined;
      return (
        <div className="space-y-2">
          {presets && (
            <div className="grid grid-cols-3 gap-1 rounded-lg border border-line bg-bg-0 p-1">
              {presets.map((preset) => {
                const active = Math.abs(Number(currentValue) - preset) < 0.001;
                return (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => updateField(key, preset)}
                    className={`rounded-md px-2 py-1 font-mono text-[11px] transition-colors ${
                      active
                        ? "bg-accent text-bg-0 font-semibold"
                        : "text-text-mid hover:bg-bg-2 hover:text-text-hi"
                    }`}
                  >
                    {Math.round(preset * 100)}%
                  </button>
                );
              })}
            </div>
          )}

          <div className="flex items-center justify-between font-mono-num text-[11px]">
            <span className="text-text-lo">{param.min}</span>
            <span className="text-accent font-medium">
              {Number(currentValue).toFixed(key === "confidence_level" ? 2 : 3)}
              {param.unit ? ` ${param.unit}` : ""}
            </span>
            <span className="text-text-lo">{param.max}</span>
          </div>
          <input
            type="range"
            min={param.min}
            max={param.max}
            step={param.step ?? 0.01}
            value={Number(currentValue)}
            onChange={(e) => updateField(key, Number(e.target.value))}
            className="lab-slider w-full"
          />
        </div>
      );
    }

    if (typeof currentValue === "boolean") {
      return (
        <button
          type="button"
          onClick={() => updateField(key, !currentValue)}
          className={`flex w-full items-center justify-between rounded-md border px-2.5 py-1.5 font-mono text-[12px] ${
            currentValue
              ? "border-accent/50 bg-accent/10 text-accent"
              : "border-line bg-bg-0 text-text-mid"
          }`}
        >
          <span>{currentValue ? "enabled" : "disabled"}</span>
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              currentValue ? "bg-accent" : "bg-text-lo"
            }`}
          />
        </button>
      );
    }

    return (
      <input
        type="text"
        value={String(currentValue)}
        onChange={(e) => updateField(key, e.target.value)}
        className="w-full rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[12px] text-text-hi focus:border-accent focus:outline-none"
      />
    );
  };

  const paramEntries = Object.entries(result.params);

  return (
    <CardShell
      componentTag="params.panel"
      runId={result.id.slice(0, 8)}
      status={result.status}
      isMock={isMock}
      simulated={isSimulatedRun(result)}
      index={index}
      className="flex w-full flex-col justify-between"
      headerRight={
        isRerunning ? (
          <span className="inline-flex items-center gap-1 font-mono text-[11px] text-accent">
            <RotateCw className="h-3 w-3 animate-spin" />
            running
          </span>
        ) : (
          <span className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
            controls
          </span>
        )
      }
    >
      <div className="space-y-3.5">
        {paramEntries.length === 0 ? (
          <div className="rounded-lg border border-line bg-bg-0/60 p-3 font-mono text-[11px] text-text-lo">
            No editable parameters for {result.method}.
          </div>
        ) : (
          paramEntries.map(([key, param]) => (
            <div key={key} className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="font-mono text-[11px] text-text-mid">
                  {key}
                </label>
                {param.editable && (
                  <span className="font-mono text-[10px] text-accent/80">
                    live rerun
                  </span>
                )}
              </div>
              {renderControl(key, param)}
            </div>
          ))
        )}

        {hasGroupSwap && (
          <button
            type="button"
            onClick={swapGroups}
            disabled={isRerunning}
            className="flex w-full items-center justify-center gap-1.5 rounded-md border border-line bg-bg-2/70 px-2.5 py-1.5 font-mono text-[11px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent disabled:opacity-50"
          >
            <ArrowLeftRight className="h-3 w-3" />
            Swap contrast ({String(mergedDraft.group_a)} ↔{" "}
            {String(mergedDraft.group_b)})
          </button>
        )}

        {preprocessing && onPreprocessingChange && preprocessingSupport && (
          <PreprocessingControls
            value={preprocessing}
            onChange={handlePreprocessingChange}
            support={preprocessingSupport}
            columns={datasetColumns}
            numericColumns={numericDatasetColumns}
            errors={preprocessingErrors ?? {}}
            steps={preprocessingSteps}
            stepsLive={preprocessingStepsLive}
            isRerunning={isRerunning}
            simulated={isSimulatedRun(result)}
          />
        )}
      </div>

      <div className="mt-5 space-y-2 border-t border-line pt-3">
        <button
          type="button"
          onClick={onPinCompare}
          className={`flex w-full items-center justify-center gap-2 rounded-lg border px-3 py-2 font-mono text-[12px] font-medium transition-colors ${
            isPinnedCompare
              ? "border-run-b/70 bg-run-b/15 text-run-b"
              : "border-accent/55 bg-accent/10 text-accent hover:bg-accent hover:text-bg-0"
          }`}
        >
          <GitCompare className="h-3.5 w-3.5" />
          {isPinnedCompare ? "Pinned for comparison" : "Pin & compare"}
        </button>

        <p className="text-[11px] leading-snug text-text-lo">
          Control changes call{" "}
          <span className="font-mono">POST /runs/&#123;id&#125;/rerun</span>{" "}
          directly and create an immutable child run.
        </p>
      </div>
    </CardShell>
  );
}
