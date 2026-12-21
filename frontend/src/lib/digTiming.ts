import type {StepEvent, StepName} from "./brain";

export type DigSteps = Partial<Record<StepName, StepEvent>>;

export function finishActiveSteps(steps: DigSteps, at: number, state: "done" | "stopped" | "error"): DigSteps {
  const result = {...steps};
  for (const event of Object.values(steps)) {
    if (event.state === "active") result[event.step] = {...event, start: event.start ?? event.at, at, state};
  }
  return result;
}

/** All lanes share one time axis. Times are measured on the client, including request latency. */
export function digTimeline(steps: DigSteps, busy: boolean, now: number) {
  const events = Object.values(steps);
  const start = Math.min(...events.map(e => e.start ?? e.at));
  if (!Number.isFinite(start)) return null;
  const last = Math.max(start, ...events.map(e => e.at));
  const end = busy ? Math.max(now, last) : last;
  const total = end - start;
  const lane = (name: StepName) => {
    const e = steps[name];
    if (!e || e.start === undefined) return null;
    const stop = e.state === "active" && busy ? end : e.at;
    const duration = Math.max(0, stop - e.start);
    return {duration, left: total ? (e.start - start) / total * 100 : 0,
      width: total ? duration / total * 100 : 0};
  };
  return {total, lane};
}
