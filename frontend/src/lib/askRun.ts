/** Client-side per-stage lifetime. Aborting the browser does not promise
 * cancellation of work already running on the server. */
// Outlast the individual 150-second request bound; still cap a stuck stage.
export const ASK_DEADLINE_MS = 155_000;
export const ASK_TIMEOUT_MESSAGE = "This investigation took too long. Try a narrower question or search the sources directly.";

export function createAskRun(deadlineMs = ASK_DEADLINE_MS) {
  const controller = new AbortController();
  const timeout = () => controller.abort(new DOMException(ASK_TIMEOUT_MESSAGE, "TimeoutError"));
  let timer = setTimeout(timeout, deadlineMs);
  let finished = false;
  const stages = new Set<string>();
  const finish = () => { finished = true; clearTimeout(timer); };
  const startStage = (stage: string) => {
    if (finished || controller.signal.aborted || stages.has(stage)) return;
    stages.add(stage);
    clearTimeout(timer);
    timer = setTimeout(timeout, deadlineMs);
  };
  controller.signal.addEventListener("abort", finish, {once: true});
  return {controller, signal: controller.signal, finish, startStage};
}

export function isAskCurrent(current: AbortController | null, candidate: AbortController) {
  return current === candidate && !candidate.signal.aborted;
}
