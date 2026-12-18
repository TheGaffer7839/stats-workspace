import { API_BASE_URL } from "@/lib/api";
import type { Plan } from "@/types/plan";
import type { DataRow, Result, Stat } from "@/types/result";

// ---------------------------------------------------------------------------
// Advanced mode contract — mirrors backend/advanced. The server picks the
// methods (deterministic rules + a dry run on the real rows) and computes
// every number; this file only types the payloads and reads values out of
// a Result for display.
// ---------------------------------------------------------------------------

export type ColumnType =
  | "number"
  | "count"
  | "category"
  | "yes/no"
  | "date/time"
  | "duration"
  | "money"
  | "place"
  | "rank"
  | "text";

export interface AdvancedColumn {
  name: string;
  type: ColumnType;
  unit: string | null;
  why: string;
  levels: number;
  n: number;
  weekday: boolean;
  derived?: boolean;
}

export interface AdvancedSuggestion {
  key: string;
  method: string;
  question: string;
  tells: string;
  family: string;
  column_roles: Record<string, string>;
  params: Record<string, unknown>;
  sampling: string;
  derive: { crosstab?: [string, string]; levels?: [string, string, string] } | null;
  caveats: string[];
}

export interface MissingCard {
  key: string;
  kind: string;
  title: string;
  missing: string;
  fix: string;
  methods: string[];
  groups?: { label: string; n: number }[];
}

export interface AdvancedSuggestResponse {
  dataset_id: string;
  n: number;
  columns: AdvancedColumn[];
  shapes: { shape: string; why: string }[];
  value: string | null;
  threshold: {
    column: string;
    value: number;
    direction: "above" | "below";
    unit: string | null;
  } | null;
  suggestions: AdvancedSuggestion[];
  missing: MissingCard[];
  ranked_by: string;
}

export interface DemoResponse {
  dataset_id: string;
  session_id: string;
  dataset_hash: string;
  source: string;
  question: string;
  why: string;
  units: Record<string, string>;
  profile: { n: number; columns: Record<string, unknown> };
  analysis: unknown;
  analysis_error: string | null;
  meta: Record<string, unknown>;
}

let demoRequest: Promise<DemoResponse> | null = null;

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    // keep null
  }
  if (!response.ok) {
    const detail = (payload as { detail?: unknown } | null)?.detail;
    throw new Error(
      typeof detail === "string" ? detail : `Request failed (${response.status})`
    );
  }
  return payload as T;
}

export const advanced = {
  suggest(
    datasetId: string,
    body: {
      entry_id?: string | null;
      numeric?: string | null;
      threshold?: number | null;
      direction?: "above" | "below";
    }
  ): Promise<AdvancedSuggestResponse> {
    const clean = Object.fromEntries(
      Object.entries(body).filter(([, v]) => v !== null && v !== undefined)
    );
    return postJson(`/datasets/${encodeURIComponent(datasetId)}/advanced/suggest`, clean);
  },
  /** Plan → confirm → run: the same integrity path as the planner. */
  async run(
    datasetId: string,
    sessionId: string,
    s: AdvancedSuggestion
  ): Promise<Result> {
    const { plan } = await postJson<{ plan: Plan; dataset_id: string }>(
      `/datasets/${encodeURIComponent(datasetId)}/advanced/plan`,
      {
        session_id: sessionId,
        method: s.method,
        column_roles: s.column_roles,
        params: s.params,
        sampling: s.sampling,
        question: s.question,
        tells: s.tells,
        ...(s.derive ? { derive: s.derive } : {}),
      }
    );
    return postJson<Result>(`/plan/${encodeURIComponent(plan.plan_id)}/confirm`, {
      candidate_rank: 1,
    });
  },
  /** One stored demo dataset per page load, even when effects run twice. */
  demo(): Promise<DemoResponse> {
    demoRequest ??= postJson<DemoResponse>("/demo/students", {}).catch((e) => {
      demoRequest = null;
      throw e;
    });
    return demoRequest;
  },
};

// ---------------------------------------------------------------------------
// Reading a Result for display (no arithmetic beyond formatting).
// ---------------------------------------------------------------------------

export function stat(result: Result, name: string): Stat | undefined {
  return result.stats.find((s) => s.name === name);
}

export function rows(result: Result, ref: string): DataRow[] {
  const d = result.data?.[ref]?.values_or_artifact_ref;
  return Array.isArray(d) ? d : [];
}

export function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

export function fmtNum(v: number | null | undefined, digits = 3): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  if (v !== 0 && Math.abs(v) < 0.001) return v.toExponential(1);
  const abs = Math.abs(v);
  const d = abs >= 100 ? 1 : abs >= 1 ? 2 : digits;
  return v.toLocaleString("en-US", { maximumFractionDigits: d });
}

export function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${(v * 100).toFixed(v < 0.1 && v > 0 ? 1 : 0)}%`;
}

export function fmtP(p: number | null | undefined): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return "—";
  if (p < 0.001) return "< 0.001";
  return p < 0.01 ? p.toFixed(4) : p.toFixed(3);
}

const STAT_LABELS: Record<string, string> = {
  probability: "Chance",
  probability_all_rows: "Chance, all rows",
  p_empirical: "Observed share",
  model_spread: "Spread across models",
  slope: "Change per year",
  fitted_change: "Fitted change over the span",
  r_squared: "R²",
  mean_difference: "Difference in means",
  mean: "Mean",
  std: "SD",
  "50%": "Median",
  count: "Past the threshold",
  n: "Rows",
  p_normal: "Normal model",
  p_lognormal: "Lognormal model",
  p_gamma: "Gamma model",
  chi2_statistic: "Chi-square",
  F_statistic: "F",
  U_statistic: "U",
  W_statistic: "W",
  r: "Correlation r",
  rho: "Spearman rho",
};

export function statLabel(name: string, result?: Result): string {
  const a = result?.params?.group_a?.value;
  const b = result?.params?.group_b?.value;
  if (name === "mean_a" && a != null) return `Mean · ${a}`;
  if (name === "mean_b" && b != null) return `Mean · ${b}`;
  if (STAT_LABELS[name]) return STAT_LABELS[name];
  if (name.startsWith("probability_given_")) return `Chance · ${name.slice(18)}`;
  return name.replace(/_/g, " ");
}

/** Up to four headline numbers, in the order the method reported them. */
export function headlineStats(result: Result): Stat[] {
  const skip = /^(n_|ks_distance|threshold$|fitted_start|fitted_end|min$|max$|25%|75%)/;
  return result.stats
    .filter((s) => typeof s.value === "number" && !skip.test(s.name))
    .slice(0, 4);
}

export type Answer = { headline: string; caveats: string[]; followup?: FollowUpInfo } & (
  | { status: "missing"; result: null; view?: undefined }
  | { status: "answered"; view?: undefined; result: Result; suggestion: AdvancedSuggestion; unit: string | null; group: string | null }
  | { status: "answered"; view: "summary"; group: null; result: null; suggestion: null; table: { columns: string[]; rows: (string | number | null)[][] } }
  | { status: "answered"; view: "leaderboard"; leaderboard: LeaderboardData; result: null; suggestion: null; unit: string; group: string }
);

// ---------------------------------------------------------------------------
// Follow-ups: one validated change on the same data, then /answer again.
// ---------------------------------------------------------------------------

export interface FollowUpChange {
  kind: "filter" | "measure" | "group" | "missing";
  column: string | null;
  keep: string[] | null;
  drop: string[] | null;
  op: "<" | "<=" | ">" | ">=" | null;
  value: number | null;
  why: string;
}

export interface FollowUpInfo {
  text: string;
  label: string | null;
  change: FollowUpChange | null;
  source: "rules" | "model" | "control" | null;
  dataset_id: string;
  question?: string;
  selection?: FollowUpSelection;
}

export interface FollowUpSelection {
  value_column: string | null;
  group_column: string | null;
}
export type AdjustChange = Pick<FollowUpChange, "kind" | "column"> & Partial<FollowUpChange>;
export interface AdjustColumn {
  name: string; type: ColumnType; unit: string | null;
  can_measure: boolean; can_group: boolean;
  values?: string[]; more_values?: number; min?: number; max?: number;
}
export async function getAdjustOptions(datasetId: string): Promise<{columns: AdjustColumn[]}> {
  const res = await fetch(`${API_BASE_URL}/datasets/${encodeURIComponent(datasetId)}/adjust`);
  if (!res.ok) throw new Error("Could not load adjustment options.");
  return res.json();
}
export function followUp(datasetId: string, question: string, text: string, change?: AdjustChange, selection?: FollowUpSelection) {
  return postJson<Answer>("/datasets/" + encodeURIComponent(datasetId) + "/followup", {
    question: question.trim(),
    followup: text.trim(),
    ...(change ? {change} : {}),
    ...(selection ? {selection} : {}),
  });
}

// ---------------------------------------------------------------------------
// Default view per data shape. The server computes every number.
// ---------------------------------------------------------------------------

export interface LeaderRow {
  currency: string;
  name: string;
  rank: number;
  change_pct: number;
  volatility_pct: number | null;
  start_date: string;
  end_date: string;
  pegged: boolean;
}

export interface LeaderboardData {
  view: "leaderboard";
  base: string;
  base_name: string;
  windows: string[];
  window: string | null;
  rows: Record<string, LeaderRow[]>;
  metric: string;
  unit: string;
}

export type ViewKind = "line" | "head_to_head" | "bars" | "leaderboard" | "events";

type ViewBase = { dataset_id: string; shape: string | null; summary: string; unit?: string | null };
export type ViewData = ViewBase & (
  | { view: "line"; x: string; y: string; aggregated: boolean; points: { t: string; y: number; n: number }[] }
  | {
      view: "head_to_head"; group: string; entities: string[];
      rows: { measure: string; label: string; unit: string | null; higher: string | null;
              sides: { label: string; mean: number | null; n: number; display?: string }[] }[];
    }
  | { view: "bars"; category: string; measure: string; hidden: number; bars: { label: string; count: number }[] }
  | (Omit<LeaderboardData, "view"> & { view: "leaderboard" })
  | {
      view: "events"; event: string; n: number; k: number; rate: number | null; ci: [number, number] | null;
      conditions: { column: string; label: string; derived: boolean;
                    levels: { label: string; n: number; k: number; rate: number | null; ci: [number, number] | null; small: boolean }[] }[];
    }
  | { view: "none" }
);

const viewCache = new Map<string, Promise<ViewData>>();
export function getView(datasetId: string, question?: string | null, view?: ViewKind) {
  const key = JSON.stringify([datasetId, question ?? null, view ?? null]);
  const hit = viewCache.get(key);
  if (hit) return hit;
  const request = postJson<ViewData>("/datasets/" + encodeURIComponent(datasetId) + "/view", {
    question: question?.trim() || null,
    view: view ?? null,
  }).catch((error) => {
    viewCache.delete(key);
    throw error;
  });
  if (viewCache.size >= 24) viewCache.delete(viewCache.keys().next().value!);
  viewCache.set(key, request);
  return request;
}

// Share confirmation and source navigation, including Strict Mode remounts.
// A second POST would create another inferential run.
const answers = new Map<string, Promise<Answer>>();
export function getAnswer(datasetId: string, question: string) {
  const key = JSON.stringify([datasetId, question.trim()]);
  const existing = answers.get(key);
  if (existing) return existing;
  const storageKey = "breakpoint.answer." + datasetId;
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (saved?.key === key) return Promise.resolve<Answer>(saved.answer);
  } catch { /* Storage can be disabled. */ }
  const request = postJson<Answer>("/datasets/" + encodeURIComponent(datasetId) + "/answer", {
    question: question.trim(),
  }).then((answer) => {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify({ key, answer }));
    } catch { /* The in-memory cache still covers navigation. */ }
    return answer;
  }).catch((error) => {
    answers.delete(key);
    throw error;
  });
  if (answers.size >= 12) answers.delete(answers.keys().next().value!);
  answers.set(key, request);
  return request;
}
