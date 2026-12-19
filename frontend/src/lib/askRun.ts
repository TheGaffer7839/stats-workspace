/** Client-side lifetime of a single investigation. A stopped browser request
 * does not promise cancellation of work already running on the server. */
export const ASK_DEADLINE_MS = 75_000;
export const ASK_TIMEOUT_MESSAGE = "This investigation took too long. Try a narrower question or search the sources directly.";

export function createAskRun(deadlineMs = ASK_DEADLINE_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new DOMException(ASK_TIMEOUT_MESSAGE, "TimeoutError")), deadlineMs);
  const finish = () => clearTimeout(timer);
  controller.signal.addEventListener("abort", finish, {once: true});
  return {controller, signal: controller.signal, finish};
}

export function isAskCurrent(current: AbortController | null, candidate: AbortController) {
  return current === candidate && !candidate.signal.aborted;
}
