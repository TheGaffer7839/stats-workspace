"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

export interface ProgressStage {
  /** Seconds after mount when this stage text appears. */
  after: number;
  text: string;
}

/** Spinner, the current step of a pending request and elapsed seconds. */
export function ProgressLabel({
  stages,
  className = "text-[13px] text-text-mid",
}: {
  stages: ProgressStage[];
  className?: string;
}) {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const id = setInterval(() => setElapsed((Date.now() - start) / 1000), 250);
    return () => clearInterval(id);
  }, []);

  const stage =
    [...stages].reverse().find((s) => elapsed >= s.after) ?? stages[0];

  return (
    <span
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 ${className}`}
    >
      <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-accent" />
      <span>{stage?.text}…</span>
      <span className="font-mono-num text-[11px] text-text-lo">
        {Math.floor(elapsed)}s
      </span>
    </span>
  );
}

export const PLAN_STAGES: ProgressStage[] = [
  { after: 0, text: "reading your data" },
  { after: 2, text: "choosing a test" },
  { after: 6, text: "mapping columns to roles" },
  { after: 10, text: "checking the proposed design" },
];

export const COMPOSE_STAGES: ProgressStage[] = [
  { after: 0, text: "composing the workspace" },
  { after: 4, text: "placing instruments" },
];

export const SUMMARY_STAGES: ProgressStage[] = [
  { after: 0, text: "writing the summary" },
  { after: 8, text: "checking every number against the result" },
];
