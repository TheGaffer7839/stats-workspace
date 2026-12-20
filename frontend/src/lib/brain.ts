/**
 * Understand-first pipeline client: interpret -> source -> answer.
 *
 * Every step announces itself twice: through the `onStep` callback and as a
 * window CustomEvent named STEP_EVENT ("breakpoint:step"), so any animation
 * (the labyrinth) can follow progress without touching this code:
 *
 *   window.addEventListener("breakpoint:step", e => console.log(e.detail))
 *   // {step:"interpret"|"source"|"answer"|"open", state:"active"|"done"|"error"|"stopped", label, detail?, at}
 */
import {API_BASE_URL} from "./api";

export type Depth = "quick fact" | "analysis";
export type IssueKind = "typo" | "nonexistent" | "impossible" | "forecast" | "ambiguous" | "premise";
/** stop = the question cannot be answered until the person picks; otherwise the most common reading was used. */
export interface Issue {kind: IssueKind; message: string; options: string[]; stop: boolean; source: "model" | "rule";
  /** facts-first: only "warning" and "block" are problems; "info" is just how the question was read. */
  severity?: "block" | "warning" | "info"}
/** facts-first: a sensible default the brain answered with, plus at most one alternative. */
export interface Assumption {text: string; alternative?: string | null}
/** facts-first: an answer in layers instead of one long line. */
export interface Layers {headline: string; found?: string[]; not_found?: string[]; searched?: string[]; suggestion?: string | null}
/** named = the question itself names it; false = the model inferred it (never shown as a chip). */
export interface ReadEntity {name: string; kind: string; status: "real" | "unknown" | "nonexistent"; named: boolean; note: string}
export interface Reading {
  question: string;
  restatement: string;
  category: string;
  depth: Depth;
  entities: ReadEntity[];
  measure: string;
  unit: string | null;
  time: {asked: string; chosen: string; default_used: boolean; start: string | null; end: string | null};
  comparison: string;
  direction: "highest" | "lowest" | null;
  shape: string;
  issues: Issue[];
  need: {row: string; columns: string[]};
  blocking: boolean;
  assumption?: Assumption | null;
}
export interface DataNeed {
  area: string; label: string; depth: Depth; row: string; rows: string; columns: string[];
  measure: string; unit: string | null; entities: string[]; window: string; window_default: boolean;
  shape: string; comparison: string; summary: string; source_types: string[];
}
export interface WebCandidate {
  preview_id: string; title: string; url: string; columns: string[]; sample: string[][]; n: number;
  score: number; reasons: string[];
}
export interface SourceResult {
  source_id: string;
  route: "analysis" | "estimate" | "catalogue" | "web" | "reference" | "missing";
  depth: Depth;
  need: DataNeed;
  tried: string[];
  catalogue?: {entry_id: string; name: string; kind: string; params: Record<string, unknown>;
    measure_column: string | null; covers: string; why: string; notes: string[]};
  web?: {query: string; candidates: WebCandidate[]; receipts?: import("@/app/EvidenceInstruments").Receipt[]};
  missing?: {message: string; options: string[]; next: string[]};
}
export type Next =
  | {kind: "catalogue"; entry_id: string; params: Record<string, unknown>; numeric: string | null; why: string}
  | {kind: "web"; preview_id: string; title: string; url: string};
export interface Offer {kind: string; label: string; question: string}
export type BrainAnswer =
  | {status: "answered"; chart?: import("@/app/brain/QuickChart").ChartData | null; line: string; kind: string; source: {name: string; url?: string | null} | null;
      offers: Offer[]; caveats: string[]; evidence?: string; verdict?: string | null;
      receipts?: import("@/app/EvidenceInstruments").Receipt[]; quotes?: {quote: string; title: string; url: string}[];
      references?: {name:string; url?:string}[]; table?: {columns: string[]; rows: unknown[][]} | null; next?: Next | null;
      layers?: Layers | null; data?: import("@/app/brain/explore").DataTable | null;
      analysis?: import("@/app/brain/explore").Analysis | null}
  | {status: "analysis"; next: Next}
  | {status: "missing"; line: string; options: string[]; tried: string[]; need: string; caveats: string[]; layers?: Layers | null};

export type StepName = "interpret" | "source" | "answer" | "open";
export type StepState = "active" | "done" | "error" | "stopped";
export interface StepEvent {step: StepName; state: StepState; label: string; detail?: string; at: number; /** when the step first went active */ start?: number}
export const STEP_EVENT = "breakpoint:step";
export const STEP_LABELS: Record<StepName, string> = {
  interpret: "Understanding the question",
  source: "Finding the data",
  answer: "Answering",
  open: "Opening the analysis",
};

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(150000)]) : AbortSignal.timeout(150000),
  });
  const result = await response.json().catch(() => null);
  signal?.throwIfAborted();
  if (!response.ok || !result) {
    throw new Error(typeof result?.detail === "string" ? result.detail : `Request failed (${response.status})`);
  }
  return result as T;
}

export const brain = {
  interpret(question: string, opts: {previous?: Pick<Reading,"question"> | null; correction?: string; depth?: Depth} = {}, signal?: AbortSignal) {
    return post<{answer: BrainAnswer} | {reading: Reading; need: DataNeed; decision_id:string}>("/brain/interpret", {
      question: question.trim(), answer_first: true,
      ...(opts.previous ? {previous: opts.previous} : {}),
      ...(opts.correction ? {correction: opts.correction} : {}),
      ...(opts.depth ? {depth: opts.depth} : {}),
    }, signal);
  },
  source(question: string, reading: Reading, decision_id:string, signal?: AbortSignal) {
    return post<SourceResult>("/brain/source", {question: question.trim(), reading, decision_id}, signal);
  },
  answer(sourceId: string, signal?: AbortSignal) {
    return post<BrainAnswer>("/brain/answer", {source_id: sourceId}, signal);
  },
};

export function emitStep(step: StepName, state: StepState, detail?: string, onStep?: (e: StepEvent) => void): StepEvent {
  const event: StepEvent = {step, state, label: STEP_LABELS[step], detail, at: Date.now()};
  onStep?.(event);
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(STEP_EVENT, {detail: event}));
  return event;
}

export interface AskOptions {
  previous?: Pick<Reading,"question"> | null;
  correction?: string;
  depth?: Depth;
  signal?: AbortSignal;
  onStep?: (e: StepEvent) => void;
  onReading?: (r: Reading, need: DataNeed) => void;
  onSource?: (s: SourceResult) => void;
}

/** Run interpret -> source -> answer. Stops after interpret when the question
 *  names something that cannot be looked up (the reading says why). */
export async function ask(question: string, opts: AskOptions = {}):
    Promise<{reading: Reading | null; need: DataNeed | null; source: SourceResult | null; answer: BrainAnswer | null}> {
  const {onStep} = opts;
  emitStep("interpret", "active", undefined, onStep);
  let read;
  try {
    read = await brain.interpret(question, opts, opts.signal);
  } catch (e) {
    if (opts.signal?.aborted) throw e;
    emitStep("interpret", "error", e instanceof Error ? e.message : undefined, onStep);
    throw e;
  }
  opts.signal?.throwIfAborted();
  if ("answer" in read) {
    emitStep("interpret", "done", undefined, onStep);
    emitStep("answer", "done", read.answer.status === "analysis" ? undefined : read.answer.line, onStep);
    return {reading:null, need:null, source:null, answer:read.answer};
  }
  emitStep("interpret", "done", read.reading.restatement, onStep);
  opts.onReading?.(read.reading, read.need);
  if (read.reading.blocking) {
    emitStep("source", "stopped", read.reading.issues[0]?.message, onStep);
    return {reading: read.reading, need: read.need, source: null, answer: null};
  }
  emitStep("source", "active", read.need.summary, onStep);
  let src: SourceResult;
  try {
    src = await brain.source(question, read.reading, read.decision_id, opts.signal);
  } catch (e) {
    if (opts.signal?.aborted) throw e;
    emitStep("source", "error", e instanceof Error ? e.message : undefined, onStep);
    throw e;
  }
  opts.signal?.throwIfAborted();
  emitStep("source", "done", src.route === "catalogue" ? src.catalogue?.name : src.route === "web"
    ? src.web?.candidates[0]?.title : src.route === "analysis" ? "Paired observations ready" : src.route === "estimate" ? "Combining sources" : src.route === "reference" ? "Published episode records ready" : "Checking other evidence", onStep);
  opts.onSource?.(src);
  emitStep("answer", "active", undefined, onStep);
  let answer: BrainAnswer;
  try {
    answer = await brain.answer(src.source_id, opts.signal);
  } catch (e) {
    if (opts.signal?.aborted) throw e;
    emitStep("answer", "error", e instanceof Error ? e.message : undefined, onStep);
    throw e;
  }
  opts.signal?.throwIfAborted();
  emitStep("answer", answer.status === "missing" ? "stopped" : "done",
    answer.status === "analysis" ? "Analysis ready to open" : answer.line, onStep);
  return {reading: read.reading, need: read.need, source: src, answer};
}

export function depthLabel(depth: Depth): string {
  return depth === "quick fact" ? "Quick fact" : "Analysis";
}
