"use client";

import { motion, useReducedMotion } from "framer-motion";
import type { ResultStatus } from "@/types/result";
import { statusColorClass } from "@/lib/format";

interface CardShellProps {
  componentTag: string;
  runId: string;
  status?: ResultStatus;
  isMock?: boolean;
  /** Result was produced by the frontend simulator (backend contract absent). */
  simulated?: boolean;
  index?: number;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

export function CardShell({
  componentTag,
  runId,
  status = "success",
  isMock = false,
  simulated = false,
  index = 0,
  headerRight,
  children,
  className = "",
}: CardShellProps) {
  const prefersReducedMotion = useReducedMotion();
  const edgeClass =
    status === "warning" || status === "blocked" || status === "error"
      ? `border-l-2 ${statusColorClass(status)}`
      : "";

  return (
    <motion.section
      initial={prefersReducedMotion ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        duration: 0.28,
        delay: prefersReducedMotion ? 0 : index * 0.06,
        ease: [0.22, 1, 0.36, 1],
      }}
      className={`relative overflow-hidden rounded-[10px] border border-line bg-bg-1 p-4 ${edgeClass} ${className}`}
    >
      {!prefersReducedMotion && (
        <div
          aria-hidden="true"
          className="animate-scanline pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-transparent via-accent/[0.045] to-transparent"
        />
      )}

      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-mono text-[11px] tracking-tight text-text-lo truncate">
            {componentTag} · <span className="text-text-mid">{runId}</span>
          </span>
          {isMock && (
            <span className="rounded border border-warn/35 bg-warn/10 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-warn">
              mock
            </span>
          )}
          {simulated && (
            <span
              className="rounded border border-run-a/40 bg-run-a/10 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-run-a"
              title="Computed by the deterministic frontend simulator — the backend preprocessing contract is not live yet."
            >
              sim
            </span>
          )}
        </div>
        {headerRight && <div className="shrink-0">{headerRight}</div>}
      </div>

      {children}
    </motion.section>
  );
}
