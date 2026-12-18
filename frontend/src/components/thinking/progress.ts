"use client";

import { useSyncExternalStore } from "react";
import { STEP_EVENT, type StepEvent } from "@/lib/brain";

/**
 * The real steps the app goes through while it works on a question. Each one
 * is a ring of the labyrinth: when a step finishes, the ball drops one ring
 * inward. When the last one finishes the ball reaches the centre.
 */
export const THINKING_STEPS = [
  { id: "understand", label: "Understanding your question" },
  { id: "find", label: "Finding a source" },
  { id: "fetch", label: "Fetching the data" },
  { id: "check", label: "Checking there’s enough data" },
  { id: "compute", label: "Computing the numbers" },
  { id: "compose", label: "Putting the answer together" },
] as const;

export type ThinkingStepId = (typeof THINKING_STEPS)[number]["id"];
/** active = working on this step; done = finished it; failed = stopped here. */
export type ThinkingStatus = "active" | "done" | "failed";

export interface ThinkingState {
  step: ThinkingStepId;
  status: ThinkingStatus;
  /** Optional plain-words override for the label under the labyrinth. */
  label?: string;
  /** On failure: what went wrong, in plain words. */
  message?: string;
}

export const THINKING_EVENT = "breakpoint:thinking";

export function stepIndex(step: ThinkingStepId): number {
  const i = THINKING_STEPS.findIndex((s) => s.id === step);
  return i < 0 ? 0 : i;
}

export function stepLabel(step: ThinkingStepId): string {
  return THINKING_STEPS[stepIndex(step)].label;
}

export function isThinkingStep(value: unknown): value is ThinkingStepId {
  return typeof value === "string" && THINKING_STEPS.some((s) => s.id === value);
}

/**
 * How many rings the ball has passed: the number of finished steps.
 * 0 = outer ring, THINKING_STEPS.length = centre (answer ready).
 */
export function ringsPassed(state: Pick<ThinkingState, "step" | "status">): number {
  return stepIndex(state.step) + (state.status === "done" ? 1 : 0);
}

// ---- a tiny shared store, so any planner can feed the animation ----------

let current: ThinkingState | null = null;
const listeners = new Set<() => void>();

function set(next: ThinkingState | null) {
  current = next;
  listeners.forEach((l) => l());
}

/**
 * Report progress. Call it from anywhere in the app (a planner, a fetch
 * handler). Also dispatched as a window CustomEvent named THINKING_EVENT, so
 * code outside React can listen. Code outside React can also *send* progress
 * by dispatching that event with a ThinkingState as `detail`.
 */
export function emitThinking(next: ThinkingState) {
  set(next);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(THINKING_EVENT, { detail: { ...next, __bp: true } }));
  }
}

/** Clear progress (nothing is being worked on). */
export function resetThinking() {
  set(null);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

if (typeof window !== "undefined") {
  window.addEventListener(THINKING_EVENT, (e) => {
    const d = (e as CustomEvent).detail as (ThinkingState & { __bp?: boolean }) | null;
    if (!d || d.__bp) return;
    if (!isThinkingStep(d.step) || !["active", "done", "failed"].includes(d.status)) return;
    set({ step: d.step, status: d.status, label: d.label, message: d.message });
  });
}

/**
 * The brain pipeline (lib/brain.ts) reports four coarse steps on the window
 * event STEP_EVENT. Map them onto the six rings:
 *   interpret -> understand; source -> find (done = source found and loaded,
 *   so fetch is finished too); answer -> check (done = numbers computed);
 *   open -> compose (done = analysis opened, ball in the centre).
 * "stopped" (a blocking reading, or data that cannot answer) and "error" both
 * settle the ball at that step with the detail as the message.
 */
export function fromBrainStep(e: Pick<StepEvent, "step" | "state" | "detail">): ThinkingState | null {
  const at: Record<StepEvent["step"], { active: ThinkingStepId; done: ThinkingStepId }> = {
    interpret: { active: "understand", done: "understand" },
    source: { active: "find", done: "fetch" },
    answer: { active: "check", done: "compute" },
    open: { active: "compose", done: "compose" },
  };
  const map = at[e.step];
  if (!map) return null;
  if (e.state === "active") return { step: map.active, status: "active" };
  if (e.state === "done") return { step: map.done, status: "done" };
  if (e.state === "error" || e.state === "stopped") return { step: map.active, status: "failed", message: e.detail };
  return null;
}

if (typeof window !== "undefined") {
  window.addEventListener(STEP_EVENT, (e) => {
    const next = fromBrainStep((e as CustomEvent<StepEvent>).detail ?? ({} as StepEvent));
    if (next) set(next);
  });
}

/** The latest reported progress, or null when nothing is being worked on. */
export function useThinking(): ThinkingState | null {
  return useSyncExternalStore(subscribe, () => current, () => null);
}
