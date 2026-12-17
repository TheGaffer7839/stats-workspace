"use client";

import { useMemo, useState } from "react";
import { CheckCircle2, Play, ShieldCheck, Sparkles } from "lucide-react";
import type {
  DatasetProfile,
  Design,
  Sampling,
  Variable,
} from "@/types/result";

export interface MethodRegistrySpec {
  id: string;
  label: string;
  category: string;
  requiredRoles: { role: string; hint: string }[];
  compatibleSamplings: Sampling[];
  inferential: boolean;
  description: string;
}

export const REGISTRY_METHODS: MethodRegistrySpec[] = [
  {
    id: "welch_t",
    label: "Welch two-sample t-test",
    category: "comparison",
    requiredRoles: [
      { role: "value", hint: "Numeric outcome column" },
      { role: "group", hint: "Two-level grouping column" },
    ],
    compatibleSamplings: ["independent"],
    inferential: true,
    description:
      "Compare two independent group means without assuming equal variances.",
  },
  {
    id: "describe",
    label: "Descriptive summary",
    category: "descriptive",
    requiredRoles: [{ role: "value", hint: "Numeric column to summarize" }],
    compatibleSamplings: [
      "independent",
      "paired",
      "repeated",
      "unknown",
      "not_applicable",
    ],
    inferential: false,
    description:
      "Count, mean, sample SD, min, quartiles, and max (no inferential test).",
  },
  {
    id: "pearson",
    label: "Pearson correlation",
    category: "association",
    requiredRoles: [
      { role: "x", hint: "First numeric variable" },
      { role: "y", hint: "Second numeric variable" },
    ],
    compatibleSamplings: ["independent"],
    inferential: true,
    description: "Linear association r with Fisher z confidence interval.",
  },
];

const SAMPLING_OPTIONS: { value: Sampling; label: string }[] = [
  { value: "independent", label: "independent (distinct units per observation)" },
  { value: "paired", label: "paired (same units measured twice)" },
  { value: "repeated", label: "repeated measures" },
  { value: "unknown", label: "unknown" },
  { value: "not_applicable", label: "not_applicable" },
];

export interface ProposedPlan {
  method: string;
  question?: string;
  sampling: Sampling;
  variables: Variable[];
  rationale?: string;
}

interface DesignConfirmCardProps {
  datasetId: string;
  profile: DatasetProfile;
  proposal?: ProposedPlan | null;
  confirmedDesign: {
    method: string;
    question: string;
    design: Design;
  } | null;
  running?: boolean;
  onConfirmAndRun: (payload: {
    dataset_id: string;
    method: string;
    question: string;
    design: Design;
  }) => void;
}

function guessRoleColumns(
  profile: DatasetProfile,
  methodId: string
): Record<string, string> {
  const cols = profile.columns;
  const numericCols = cols.filter((c) => {
    const dt = (profile.dtypes[c] ?? "").toLowerCase();
    return dt.includes("int") || dt.includes("float");
  });
  const nonNumericCols = cols.filter((c) => !numericCols.includes(c));

  if (methodId === "welch_t") {
    const valueCol = numericCols[0] ?? cols[0] ?? "";
    const groupCol =
      nonNumericCols[0] ?? cols.find((c) => c !== valueCol) ?? "";
    return { value: valueCol, group: groupCol };
  }
  if (methodId === "pearson") {
    return {
      x: numericCols[0] ?? cols[0] ?? "",
      y: numericCols[1] ?? cols.find((c) => c !== (numericCols[0] ?? cols[0])) ?? "",
    };
  }
  return { value: numericCols[0] ?? cols[0] ?? "" };
}

export function DesignConfirmCard({
  datasetId,
  profile,
  proposal = null,
  confirmedDesign,
  running = false,
  onConfirmAndRun,
}: DesignConfirmCardProps) {
  const [collapsed, setCollapsed] = useState(false);

  const initialMethod = proposal?.method ?? "welch_t";
  const [methodId, setMethodId] = useState<string>(initialMethod);
  const [sampling, setSampling] = useState<Sampling>(
    proposal?.sampling ?? "independent"
  );
  const [samplingConfirmed, setSamplingConfirmed] = useState<boolean>(false);
  const [question, setQuestion] = useState<string>(
    proposal?.question ?? "How do the group means differ?"
  );
  const [roleMap, setRoleMap] = useState<Record<string, string>>(() => {
    if (proposal?.variables?.length) {
      return Object.fromEntries(
        proposal.variables.map((v) => [v.role, v.name])
      );
    }
    return guessRoleColumns(profile, initialMethod);
  });

  const spec = useMemo(
    () =>
      REGISTRY_METHODS.find((m) => m.id === methodId) ?? REGISTRY_METHODS[0],
    [methodId]
  );

  const handleMethodChange = (nextId: string) => {
    setMethodId(nextId);
    setRoleMap(guessRoleColumns(profile, nextId));
    setSamplingConfirmed(false);
    if (nextId === "welch_t") {
      setQuestion("How do the group means differ?");
    } else if (nextId === "describe") {
      setQuestion("What is the distribution of this measurement?");
    } else if (nextId === "pearson") {
      setQuestion("How strongly are X and Y linearly associated?");
    }
  };

  const mappedValues = spec.requiredRoles.map((r) => roleMap[r.role] ?? "");
  const allMapped = mappedValues.every((v) => v.length > 0);
  const distinctCols = new Set(mappedValues).size === mappedValues.length;
  const samplingCompatible = spec.compatibleSamplings.includes(sampling);

  const canRun =
    allMapped && distinctCols && samplingConfirmed && !running;

  const isConfirmedState = confirmedDesign !== null && collapsed;

  if (isConfirmedState && confirmedDesign) {
    return (
      <section className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-line bg-bg-1 px-4 py-2.5">
        <div className="flex items-center gap-2.5 min-w-0">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-ok" />
          <span className="font-mono text-[11px] text-text-lo">
            design.confirm
          </span>
          <span className="rounded border border-ok/35 bg-ok/10 px-2 py-0.5 font-mono text-[11px] text-ok">
            confirmed
          </span>
          <span className="font-mono text-[12px] text-text-hi truncate">
            {confirmedDesign.method} · {confirmedDesign.design.sampling} ·{" "}
            {confirmedDesign.design.variables
              .map((v) => `${v.role}=${v.name}`)
              .join(", ")}
          </span>
        </div>
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          className="rounded-md border border-line bg-bg-2 px-2.5 py-1 font-mono text-[11px] text-text-mid hover:border-accent/60 hover:text-accent"
        >
          edit / new run
        </button>
      </section>
    );
  }

  const borderStyle = samplingConfirmed
    ? "border border-line"
    : "border border-dashed border-accent/70";

  return (
    <section
      className={`rounded-[10px] bg-bg-1 p-4 space-y-4 transition-colors ${borderStyle}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] text-text-lo">
            design.confirm · {datasetId.slice(0, 8)}
          </span>
          {proposal ? (
            <span className="inline-flex items-center gap-1 rounded border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] text-accent">
              <Sparkles className="h-3 w-3" /> AI proposed
            </span>
          ) : (
            <span className="rounded border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] text-accent">
              manual design gate
            </span>
          )}
        </div>

        <span className="font-mono text-[11px] text-text-lo">
          {samplingConfirmed
            ? "design.confirmed = true"
            : "confirm sampling before inference"}
        </span>
      </div>

      {proposal?.rationale && (
        <p className="rounded-lg border border-accent/30 bg-accent/[0.04] px-3 py-2 text-[13px] text-text-hi">
          {proposal.rationale}
        </p>
      )}

      {/* Method Selection */}
      <div className="space-y-2">
        <div className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
          1. Statistical Method (registry)
        </div>
        <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
          {REGISTRY_METHODS.map((m) => {
            const selected = m.id === methodId;
            return (
              <button
                key={m.id}
                type="button"
                onClick={() => handleMethodChange(m.id)}
                className={`rounded-lg border p-2.5 text-left transition-colors ${
                  selected
                    ? "border-accent bg-accent/10"
                    : "border-line bg-bg-0/60 hover:border-text-lo"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12px] font-semibold text-text-hi">
                    {m.id}
                  </span>
                  <span className="font-mono text-[10px] text-text-lo">
                    {m.inferential ? "inferential" : "descriptive"}
                  </span>
                </div>
                <div className="mt-1 text-[11px] leading-snug text-text-mid">
                  {m.description}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Column Role Mapping */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="space-y-2 md:col-span-2">
          <div className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            2. Column Role Mapping
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {spec.requiredRoles.map(({ role, hint }) => (
              <div
                key={role}
                className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[11px] font-medium text-run-a">
                    role: {role}
                  </span>
                  <span className="text-[10px] text-text-lo">{hint}</span>
                </div>
                <select
                  value={roleMap[role] ?? ""}
                  onChange={(e) =>
                    setRoleMap((prev) => ({ ...prev, [role]: e.target.value }))
                  }
                  className="w-full rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[12px] text-text-hi focus:border-accent focus:outline-none"
                >
                  <option value="" disabled>
                    Select column…
                  </option>
                  {profile.columns.map((col) => (
                    <option key={col} value={col}>
                      {col} ({profile.dtypes[col]})
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
          {!distinctCols && (
            <p className="font-mono text-[11px] text-fail">
              Each role must map to a distinct column.
            </p>
          )}
        </div>

        {/* Sampling Design */}
        <div className="space-y-2">
          <div className="font-mono text-[11px] uppercase tracking-wider text-text-mid">
            3. Sampling Design
          </div>
          <div className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-2">
            <select
              value={sampling}
              onChange={(e) => {
                setSampling(e.target.value as Sampling);
                setSamplingConfirmed(false);
              }}
              className="w-full rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[12px] text-text-hi focus:border-accent focus:outline-none"
            >
              {SAMPLING_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            {!samplingCompatible && (
              <p className="font-mono text-[11px] text-warn">
                {spec.id} expects {spec.compatibleSamplings.join(" / ")}; running with {sampling} will return a blocked Result.
              </p>
            )}

            <label className="flex cursor-pointer items-start gap-2 pt-1 text-[12px] text-text-hi">
              <input
                type="checkbox"
                checked={samplingConfirmed}
                onChange={(e) => setSamplingConfirmed(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-[#D4FF3A]"
              />
              <span>
                I confirm sampling is{" "}
                <span className="font-mono text-accent">{sampling}</span>
              </span>
            </label>
          </div>
        </div>
      </div>

      {/* Question + Confirm Action */}
      <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Research question (stored on Result)…"
          className="flex-1 rounded-lg border border-line bg-bg-2 px-3 py-2 text-[13px] text-text-hi placeholder:text-text-lo focus:border-accent focus:outline-none"
        />

        <button
          type="button"
          disabled={!canRun}
          onClick={() => {
            const variables: Variable[] = spec.requiredRoles.map(({ role }) => ({
              name: roleMap[role],
              role,
            }));
            setCollapsed(true);
            onConfirmAndRun({
              dataset_id: datasetId,
              method: spec.id,
              question: question.trim() || spec.label,
              design: {
                sampling,
                confirmed: samplingConfirmed,
                variables,
              },
            });
          }}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2 font-mono text-[12px] font-semibold text-bg-0 transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {running ? (
            <>Running…</>
          ) : (
            <>
              <ShieldCheck className="h-4 w-4" />
              Confirm design &amp; run
              <Play className="h-3.5 w-3.5 fill-current" />
            </>
          )}
        </button>
      </div>
    </section>
  );
}
