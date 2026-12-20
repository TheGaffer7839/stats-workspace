import type {LiveFinding} from "@/app/live/types";

/** How many runs in a row must land on a new verdict before the card changes. */
export const RUNS_TO_CHANGE = 2;

/**
 * Hold the read: one run that disagrees is noted, not shown. The verdict changes only when RUNS_TO_CHANGE runs in a
 * row land on the same new verdict. The data always moves to the newest run, so the analysis works on what is current.
 */
export function hold(kept: LiveFinding | undefined, fresh: LiveFinding, at = new Date().toISOString()): LiveFinding {
  const latest = {data: fresh.data ?? kept?.data ?? null, dig: fresh.dig ?? kept?.dig, checked: at};
  if (!kept?.sources.length) return {...fresh, ...latest, pending: null};
  if (!fresh.sources.length) return {...kept, checked: at};                // a run that found nothing changes nothing
  if (fresh.verdict === kept.verdict) return {...kept, ...latest, pending: null};
  const count = kept.pending?.verdict === fresh.verdict ? kept.pending.count + 1 : 1;
  if (count >= RUNS_TO_CHANGE) return {...fresh, ...latest, pending: null};
  return {...kept, ...latest, pending: {verdict: fresh.verdict, count, at}};
}
