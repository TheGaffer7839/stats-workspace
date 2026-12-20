"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Play,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import type {
  DatasetProfile,
  Design,
  Sampling,
  Scalar,
  Variable,
} from "@/types/result";
import type { MethodSpec, Plan, PlanConfirmation } from "@/types/plan";
import { PLAN_STAGES, ProgressLabel } from "@/components/system/ProgressLabel";

const SAMPLING_OPTIONS: { value: Sampling; label: string }[] = [
  { value: "independent", label: "independent (distinct units per observation)" },
  { value: "paired", label: "paired (same units measured twice)" },
  { value: "repeated", label: "repeated measures" },
  { value: "unknown", label: "unknown" },
  { value: "not_applicable", label: "not_applicable" },
];

const ROLE_HINTS: Record<string, string> = {
  numeric: "Numeric column",
  categorical: "Grouping column",
  binary: "0/1 column",
};

export interface ManualRunPayload {
  dataset_id: string;
  method: string;
  question: string;
  design: Design;
  params?: Record<string, Scalar>;
}

interface DesignConfirmCardProps {
  datasetId: string;
  profile: DatasetProfile;
  methods?: MethodSpec[] | null;
  methodsError?: string | null;
  plan?: Plan | null;
  planning?: boolean;
  planningQuestion?: string | null;
  planRejection?: string[] | null;
  planError?: string | null;
  confirmedDesign: {
    method: string;
    question: string;
    design: Design;
  } | null;
  running?: boolean;
  onConfirmPlan?: (planId: string, body: PlanConfirmation) => void;
  onConfirmAndRun: (payload: ManualRunPayload) => void;
}

function isNumericDtype(profile: DatasetProfile, col: string): boolean {
  const dt = (profile.dtypes[col] ?? "").toLowerCase();
  return dt.includes("int") || dt.includes("float");
}

function guessRoleColumns(
  profile: DatasetProfile,
  method: MethodSpec | undefined
): Record<string, string> {
  if (!method) return {};
  const cols = profile.columns;
  const numeric = cols.filter((c) => isNumericDtype(profile, c));
  const other = cols.filter((c) => !numeric.includes(c));
  const used = new Set<string>();
  const out: Record<string, string> = {};
  for (const [role, kind] of Object.entries(method.required_roles)) {
    const pool = kind === "categorical" ? [...other, ...numeric] : numeric;
    const pick = pool.find((c) => !used.has(c)) ?? "";
    if (pick) used.add(pick);
    out[role] = pick;
  }
  return out;
}

function defaultQuestion(method: MethodSpec | undefined): string {
  if (!method) return "";
  return method.description.split("\n")[0].trim();
}

const sectionLabel =
  "font-mono text-[11px] uppercase tracking-wider text-text-mid";
const selectClass =
  "w-full rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[12px] text-text-hi focus:border-accent focus:outline-none";

function RoleMapping({
  profile,
  roles,
  roleMap,
  onChange,
}: {
  profile: DatasetProfile;
  roles: Record<string, string>;
  roleMap: Record<string, string>;
  onChange: (role: string, col: string) => void;
}) {
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      {Object.entries(roles).map(([role, kind]) => (
        <div
          key={role}
          className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-1.5"
        >
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-medium text-run-a">
              role: {role}
            </span>
            <span className="text-[10px] text-text-lo">
              {ROLE_HINTS[kind] ?? kind}
            </span>
          </div>
          <select
            value={roleMap[role] ?? ""}
            onChange={(e) => onChange(role, e.target.value)}
            className={selectClass}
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
  );
}

export function DesignConfirmCard({
  datasetId,
  profile,
  methods = null,
  methodsError = null,
  plan = null,
  planning = false,
  planningQuestion = null,
  planRejection = null,
  planError = null,
  confirmedDesign,
  running = false,
  onConfirmPlan,
  onConfirmAndRun,
}: DesignConfirmCardProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mode, setMode] = useState<"plan" | "manual" | "idle">(
    plan ? "plan" : planRejection ? "manual" : "idle"
  );

  const methodById = useMemo(
    () => new Map((methods ?? []).map((m) => [m.id, m])),
    [methods]
  );

  // ---- AI proposal state ----
  const [rank, setRank] = useState<number>(plan?.candidates[0]?.rank ?? 1);
  const candidate = plan?.candidates.find((c) => c.rank === rank) ?? null;
  const [planRoles, setPlanRoles] = useState<Record<string, string>>(
    plan?.candidates[0]?.column_roles ?? {}
  );
  const [planSampling, setPlanSampling] = useState<Sampling>(
    plan?.proposed_design.sampling ?? "independent"
  );
  const [answers, setAnswers] = useState<Record<string, string>>({});

  // ---- manual picker state ----
  const [methodId, setMethodId] = useState<string>("");
  const manualMethod =
    methodById.get(methodId) ?? methodById.get("welch_t") ?? methods?.[0];
  const [roleMap, setRoleMap] = useState<Record<string, string> | null>(null);
  const manualRoles = roleMap ?? guessRoleColumns(profile, manualMethod);
  const [sampling, setSampling] = useState<Sampling>("independent");
  const [samplingConfirmed, setSamplingConfirmed] = useState(false);
  const [question, setQuestion] = useState<string | null>(null);
  const [paramDraft, setParamDraft] = useState<Record<string, string>>({});

  if (confirmedDesign !== null && collapsed) {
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

  const header = (badge: React.ReactNode, right: React.ReactNode) => (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <span className="font-mono text-[11px] text-text-lo">
          design.confirm · {datasetId.slice(0, 8)}
        </span>
        {badge}
      </div>
      <span className="font-mono text-[11px] text-text-lo">{right}</span>
    </div>
  );

  const aiBadge = (
    <span className="inline-flex items-center gap-1 rounded border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] text-accent">
      <Sparkles className="h-3 w-3" /> AI proposed
    </span>
  );

  const manualLink = (label = "choose method manually") => (
    <button
      type="button"
      onClick={() => setMode("manual")}
      className="font-mono text-[11px] text-text-mid underline decoration-dotted underline-offset-4 hover:text-accent"
    >
      {label}
    </button>
  );

  // ---------- planning in progress ----------
  if (planning) {
    return (
      <section className="rounded-[10px] border border-dashed border-accent/70 bg-bg-1 p-4 space-y-3">
        {header(aiBadge, "planning…")}
        <div className="space-y-1.5">
          <div className="font-mono text-[11px] text-text-lo">
            question: <span className="text-text-mid">{planningQuestion}</span>
          </div>
          <ProgressLabel stages={PLAN_STAGES} />
        </div>
        <div className="h-16 w-full animate-pulse rounded-lg bg-bg-2/70" />
      </section>
    );
  }

  // ---------- idle: no question yet ----------
  if (mode === "idle" && !plan) {
    return (
      <section className="rounded-[10px] border border-dashed border-accent/70 bg-bg-1 p-4 space-y-3">
        {header(
          <span className="rounded border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] text-accent">
            awaiting question
          </span>,
          "nothing runs until you confirm"
        )}
        <p className="text-[13px] text-text-mid">
          Ask a research question in the command bar below. The AI proposes a
          method, column roles and sampling design for you to check.
        </p>
        {planError && (
          <p className="rounded-lg border border-fail/40 bg-fail/10 px-3 py-2 font-mono text-[11px] text-fail">
            Planner error: {planError}
          </p>
        )}
        {manualLink()}
      </section>
    );
  }

  // ---------- AI proposal ----------
  if (mode === "plan" && plan && candidate) {
    const spec = methodById.get(candidate.method);
    const roles: Record<string, string> =
      spec?.required_roles ??
      Object.fromEntries(Object.keys(candidate.column_roles).map((r) => [r, ""]));
    const mapped = Object.keys(roles).map((r) => planRoles[r] ?? "");
    const allMapped = mapped.every(Boolean);
    const distinct = new Set(mapped).size === mapped.length;
    const compatible = spec
      ? spec.compatible_designs.includes(planSampling)
      : true;
    const rolesEdited =
      JSON.stringify(planRoles) !== JSON.stringify(candidate.column_roles);
    const canConfirm = allMapped && distinct && compatible && !running;

    return (
      <section className="rounded-[10px] border border-dashed border-accent/70 bg-bg-1 p-4 space-y-4">
        {header(aiBadge, `plan ${plan.plan_id.slice(0, 8)} · not run yet`)}

        <div className="space-y-1.5">
          <div className="font-mono text-[11px] text-text-lo">
            question: <span className="text-text-mid">{plan.question}</span>
          </div>
          <p className="rounded-lg border border-accent/30 bg-accent/[0.04] px-3 py-2 text-[13px] text-text-hi">
            {plan.interpretation}
          </p>
        </div>

        {/* 1. ranked candidates */}
        <div className="space-y-2">
          <div className={sectionLabel}>1. Candidate methods (ranked)</div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {plan.candidates.map((c) => {
              const selected = c.rank === rank;
              const cs = methodById.get(c.method);
              return (
                <button
                  key={c.rank}
                  type="button"
                  onClick={() => {
                    setRank(c.rank);
                    setPlanRoles(c.column_roles);
                  }}
                  className={`rounded-lg border p-2.5 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent/10"
                      : "border-line bg-bg-0/60 hover:border-text-lo"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[12px] font-semibold text-text-hi">
                      #{c.rank} {c.method}
                    </span>
                    <span className="font-mono text-[10px] text-text-lo">
                      {cs ? (cs.inferential ? "inferential" : "descriptive") : ""}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] leading-snug text-text-mid">
                    {c.why}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {/* 2. column roles */}
          <div className="space-y-2 md:col-span-2">
            <div className="flex items-center gap-2">
              <div className={sectionLabel}>2. Column roles</div>
              {rolesEdited && (
                <span className="font-mono text-[10px] text-warn">edited</span>
              )}
            </div>
            <RoleMapping
              profile={profile}
              roles={roles}
              roleMap={planRoles}
              onChange={(role, col) =>
                setPlanRoles((prev) => ({ ...prev, [role]: col }))
              }
            />
            {!distinct && (
              <p className="font-mono text-[11px] text-fail">
                Each role must map to a distinct column.
              </p>
            )}
          </div>

          {/* 3. sampling */}
          <div className="space-y-2">
            <div className={sectionLabel}>3. Sampling design</div>
            <div className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-2">
              <select
                value={planSampling}
                onChange={(e) => setPlanSampling(e.target.value as Sampling)}
                className={selectClass}
              >
                {SAMPLING_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <p className="text-[11px] leading-snug text-text-mid">
                <span className="font-mono text-[10px] text-accent">AI: </span>
                {plan.proposed_design.reasoning}
              </p>
              {!compatible && spec && (
                <p className="font-mono text-[11px] text-warn">
                  {spec.id} needs {spec.compatible_designs.join(" / ")}.
                </p>
              )}
            </div>
          </div>
        </div>

        {(plan.assumptions_to_state.length > 0 ||
          plan.clarifying_questions.length > 0) && (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {plan.assumptions_to_state.length > 0 && (
              <div className="space-y-2">
                <div className={sectionLabel}>Assumptions to state</div>
                <ul className="space-y-1 rounded-lg border border-line bg-bg-0/70 p-2.5 text-[12px] text-text-mid">
                  {plan.assumptions_to_state.map((a) => (
                    <li key={a} className="flex gap-2">
                      <span className="text-text-lo">•</span>
                      <span>{a}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {plan.clarifying_questions.length > 0 && (
              <div className="space-y-2">
                <div className={sectionLabel}>Clarifying questions</div>
                <div className="space-y-2 rounded-lg border border-line bg-bg-0/70 p-2.5">
                  {plan.clarifying_questions.map((q) => (
                    <div key={q.id} className="space-y-1.5">
                      <div className="text-[12px] text-text-hi">{q.text}</div>
                      {q.options && q.options.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {q.options.map((opt) => {
                            const active = answers[q.id] === opt;
                            return (
                              <button
                                key={opt}
                                type="button"
                                onClick={() =>
                                  setAnswers((prev) => {
                                    const next = { ...prev };
                                    if (active) delete next[q.id];
                                    else next[q.id] = opt;
                                    return next;
                                  })
                                }
                                className={`rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors ${
                                  active
                                    ? "border-accent bg-accent text-bg-0 font-semibold"
                                    : "border-line text-text-mid hover:text-text-hi"
                                }`}
                              >
                                {opt}
                              </button>
                            );
                          })}
                        </div>
                      ) : (
                        <input
                          type="text"
                          value={answers[q.id] ?? ""}
                          onChange={(e) =>
                            setAnswers((prev) => {
                              const next = { ...prev };
                              if (e.target.value) next[q.id] = e.target.value;
                              else delete next[q.id];
                              return next;
                            })
                          }
                          placeholder="Your answer (optional)"
                          className="w-full rounded-md border border-line bg-bg-2 px-2.5 py-1 text-[12px] text-text-hi placeholder:text-text-lo focus:border-accent focus:outline-none"
                        />
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center sm:justify-between">
          {manualLink()}
          <button
            type="button"
            disabled={!canConfirm}
            onClick={() => {
              setCollapsed(true);
              onConfirmPlan?.(plan.plan_id, {
                candidate_rank: candidate.rank,
                design: { sampling: planSampling },
                answers,
                ...(rolesEdited ? { column_roles: planRoles } : {}),
              });
            }}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2 font-mono text-[12px] font-semibold text-bg-0 transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {running ? (
              <>Running…</>
            ) : (
              <>
                <ShieldCheck className="h-4 w-4" />
                Confirm &amp; run
                <Play className="h-3.5 w-3.5 fill-current" />
              </>
            )}
          </button>
        </div>
      </section>
    );
  }

  // ---------- manual picker (GET /methods) ----------
  const roles = manualMethod?.required_roles ?? {};
  const mappedValues = Object.keys(roles).map((r) => manualRoles[r] ?? "");
  const allMapped = mappedValues.every(Boolean);
  const distinctCols = new Set(mappedValues).size === mappedValues.length;
  const samplingCompatible =
    manualMethod?.compatible_designs.includes(sampling) ?? false;
  const requiredParams = Object.entries(manualMethod?.params_schema ?? {}).filter(
    ([, p]) => p.required && p.default === null && p.editable
  );
  const paramsReady = requiredParams.every(
    ([key]) => (paramDraft[key] ?? "").trim() !== ""
  );
  const canRun =
    Boolean(manualMethod) &&
    allMapped &&
    distinctCols &&
    samplingConfirmed &&
    paramsReady &&
    !running;
  const questionText = question ?? defaultQuestion(manualMethod);
  const categories = Array.from(
    new Set((methods ?? []).map((m) => m.category))
  );

  return (
    <section
      className={`rounded-[10px] bg-bg-1 p-4 space-y-4 transition-colors ${
        samplingConfirmed ? "border border-line" : "border border-dashed border-accent/70"
      }`}
    >
      {header(
        <span className="rounded border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] text-accent">
          manual design gate
        </span>,
        samplingConfirmed ? "design.confirmed = true" : "confirm sampling before inference"
      )}

      {planRejection && (
        <div className="space-y-1 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2">
          <div className="flex items-center gap-1.5 font-mono text-[11px] text-warn">
            <AlertTriangle className="h-3.5 w-3.5" />
            The planner found no valid method for this question
          </div>
          <ul className="space-y-0.5 font-mono text-[11px] text-text-mid">
            {planRejection.map((r) => (
              <li key={r}>– {r}</li>
            ))}
          </ul>
          <div className="text-[11px] text-text-mid">
            Pick a method manually below.
          </div>
        </div>
      )}

      {/* 1. method */}
      <div className="space-y-2">
        <div className={sectionLabel}>1. Statistical method (registry)</div>
        {methods === null ? (
          <div className="font-mono text-[11px] text-text-lo">
            {methodsError ? `Could not load methods: ${methodsError}` : "loading /methods…"}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            <select
              value={manualMethod?.id ?? ""}
              onChange={(e) => {
                setMethodId(e.target.value);
                setRoleMap(null);
                setQuestion(null);
                setParamDraft({});
                setSamplingConfirmed(false);
              }}
              className={selectClass}
            >
              {categories.map((cat) => (
                <optgroup key={cat} label={cat}>
                  {methods
                    .filter((m) => m.category === cat)
                    .map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.id}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
            <div className="md:col-span-2 rounded-lg border border-line bg-bg-0/60 px-2.5 py-1.5 text-[11px] leading-snug text-text-mid">
              <span className="mr-2 font-mono text-[10px] text-text-lo">
                {manualMethod?.inferential ? "inferential" : "descriptive"} ·{" "}
                {manualMethod?.category}
              </span>
              {manualMethod?.description}
            </div>
          </div>
        )}
      </div>

      {manualMethod && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="space-y-2 md:col-span-2">
            <div className={sectionLabel}>2. Column role mapping</div>
            <RoleMapping
              profile={profile}
              roles={roles}
              roleMap={manualRoles}
              onChange={(role, col) =>
                setRoleMap({ ...manualRoles, [role]: col })
              }
            />
            {!distinctCols && (
              <p className="font-mono text-[11px] text-fail">
                Each role must map to a distinct column.
              </p>
            )}
            {requiredParams.length > 0 && (
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {requiredParams.map(([key, p]) => (
                  <label
                    key={key}
                    className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-1.5"
                  >
                    <span className="font-mono text-[11px] font-medium text-run-a">
                      param: {key}
                    </span>
                    {p.choices ? (
                      <select
                        value={paramDraft[key] ?? ""}
                        onChange={(e) =>
                          setParamDraft((prev) => ({ ...prev, [key]: e.target.value }))
                        }
                        className={selectClass}
                      >
                        <option value="" disabled>
                          Select…
                        </option>
                        {p.choices.map((c) => (
                          <option key={String(c)} value={String(c)}>
                            {String(c)}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type={p.type === "number" || p.type === "integer" ? "number" : "text"}
                        value={paramDraft[key] ?? ""}
                        onChange={(e) =>
                          setParamDraft((prev) => ({ ...prev, [key]: e.target.value }))
                        }
                        className={selectClass}
                      />
                    )}
                  </label>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2">
            <div className={sectionLabel}>3. Sampling design</div>
            <div className="rounded-lg border border-line bg-bg-0/70 p-2.5 space-y-2">
              <select
                value={sampling}
                onChange={(e) => {
                  setSampling(e.target.value as Sampling);
                  setSamplingConfirmed(false);
                }}
                className={selectClass}
              >
                {SAMPLING_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              {!samplingCompatible && (
                <p className="font-mono text-[11px] text-warn">
                  {manualMethod.id} expects{" "}
                  {manualMethod.compatible_designs.join(" / ")}; running with{" "}
                  {sampling} will return a blocked Result.
                </p>
              )}
              <label className="flex cursor-pointer items-start gap-2 pt-1 text-[12px] text-text-hi">
                <input
                  type="checkbox"
                  checked={samplingConfirmed}
                  onChange={(e) => setSamplingConfirmed(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[var(--bp-bright)]"
                />
                <span>
                  I confirm sampling is{" "}
                  <span className="font-mono text-accent">{sampling}</span>
                </span>
              </label>
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
        {plan && (
          <button
            type="button"
            onClick={() => setMode("plan")}
            className="font-mono text-[11px] text-text-mid underline decoration-dotted underline-offset-4 hover:text-accent"
          >
            back to AI plan
          </button>
        )}
        <input
          type="text"
          value={questionText}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Research question (stored on Result)…"
          className="flex-1 rounded-lg border border-line bg-bg-2 px-3 py-2 text-[13px] text-text-hi placeholder:text-text-lo focus:border-accent focus:outline-none"
        />
        <button
          type="button"
          disabled={!canRun}
          onClick={() => {
            if (!manualMethod) return;
            const variables: Variable[] = Object.keys(roles).map((role) => ({
              name: manualRoles[role],
              role,
            }));
            const params: Record<string, Scalar> = {};
            for (const [key, p] of requiredParams) {
              const raw = paramDraft[key];
              params[key] =
                p.type === "number" || p.type === "integer" ? Number(raw) : raw;
            }
            setCollapsed(true);
            onConfirmAndRun({
              dataset_id: datasetId,
              method: manualMethod.id,
              question: questionText.trim() || manualMethod.id,
              design: { sampling, confirmed: samplingConfirmed, variables },
              params,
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
