// Adjust ("tweak it") for Start answers: the server keeps the rows behind the answer; the client
// keeps the list of steps, so undo is dropping the last one. Python recomputes every number.
import {API_BASE_URL} from "@/lib/api";
import type {Next, Reading} from "@/lib/brain";

export type StepKind = "window" | "filter" | "cutoff" | "measure" | "group" | "compare" | "direction";
export interface AdjustStep {
  kind: StepKind; column?: string; start?: string; end?: string; keep?: string[]; drop?: string[];
  op?: "<" | "<=" | ">" | ">="; value?: number; values?: string[]; how?: "sum" | "mean";
  direction?: "highest" | "lowest";
}
export interface ColumnChoice {column: string; label: string}
export type Control =
  | {kind: "window"; axis: "year" | "date"; column: string; min: string; max: string; values?: string[]}
  | {kind: "filter"; columns: (ColumnChoice & {values: string[]})[]}
  | {kind: "cutoff"; columns: (ColumnChoice & {min: number; max: number})[]}
  | {kind: "measure"; current: string; current_label: string; columns: (ColumnChoice & {min: number; max: number})[]}
  | {kind: "group"; columns: ColumnChoice[]}
  | {kind: "compare"; column: string; label: string; values: string[]}
  | {kind: "direction"};
export interface TableView {columns: string[]; rows: unknown[][]}
export type AdjustResult =
  | {status: "answered"; line: string; kind: string; labels: string[]; rows: number; table: TableView;
      note?: string | null; controls: Control[]}
  | {status: "missing"; line: string; labels: string[]; rows: number; controls: Control[]}
  | {status: "unusable"; message: string};
export interface CalcInput {value: string; label: string}
export interface CalcRef {calc_id: string; inputs: CalcInput[]}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, body === undefined ? {signal: AbortSignal.timeout(60000)} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    signal: AbortSignal.timeout(90000),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(typeof result?.detail === "string" ? result.detail : `Request failed (${response.status})`);
  }
  return result as T;
}

export const adjustApi = {
  open(question: string, reading: Reading, line: string, next: Next) {
    return call<AdjustResult & {adjust_id: string; dataset_id: string}>("/brain/adjust/open", {question, reading, line, next});
  },
  apply(adjust_id: string, steps: AdjustStep[]) {
    return call<AdjustResult>("/brain/adjust", {adjust_id, steps});
  },
  text(adjust_id: string, steps: AdjustStep[], text: string) {
    return call<{status: "step"; step: AdjustStep} | {status: "unusable"; message: string}>("/brain/adjust/text", {adjust_id, steps, text});
  },
  calc(calc_id: string, inputs: Record<string, string>) {
    return call<{status: "answered"; line: string; table: TableView | null; chart?: import("@/app/brain/QuickChart").ChartData | null} | {status: "unusable"; message: string}>(
      "/brain/adjust/calc", {calc_id, inputs});
  },
  /** The partner's column options for the stored data (GET /datasets/{id}/adjust). */
  columns(dataset_id: string) {
    return call<{columns: {name: string; type: string; unit?: string | null}[]}>(`/datasets/${encodeURIComponent(dataset_id)}/adjust`);
  },
};
