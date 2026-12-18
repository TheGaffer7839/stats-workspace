"use client";

import { motion, useReducedMotion } from "framer-motion";
import { ArrowRight, Check, CircleAlert, PencilLine } from "lucide-react";
import type { TextPreview } from "@/types/result";
import { CardShell } from "./CardShell";

interface TextPreviewCardProps {
  preview: TextPreview;
  confirming?: boolean;
  onConfirm: () => void;
  onEdit: () => void;
  index?: number;
}

const STATUS_COPY: Record<TextPreview["status"], { label: string; cls: string }> = {
  ok: { label: "ready", cls: "border-ok/40 bg-ok/10 text-ok" },
  needs_review: { label: "check flagged values", cls: "border-warn/40 bg-warn/10 text-warn" },
  unreadable: { label: "nothing readable", cls: "border-fail/40 bg-fail/10 text-fail" },
};

function cell(value: string | number | null) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : value.toPrecision(4);
  return value;
}

/**
 * data.from_text: the model copied cells out of the user's text; Python read
 * every number. Shows each conversion and every value it refused to guess.
 * Nothing is a dataset until Confirm.
 */
export function TextPreviewCard({
  preview,
  confirming = false,
  onConfirm,
  onEdit,
  index = 0,
}: TextPreviewCardProps) {
  const reduce = useReducedMotion();
  const status = STATUS_COPY[preview.status];
  const flaggedRows = new Set(
    preview.issues.filter((i) => typeof i.row === "number").map((i) => `${i.row}:${i.column ?? ""}`)
  );
  const item = (i: number) =>
    reduce
      ? {}
      : {
          initial: { opacity: 0, y: 4 },
          animate: { opacity: 1, y: 0 },
          transition: { delay: 0.05 * i, duration: 0.22, ease: [0.22, 1, 0.36, 1] as const },
        };

  return (
    <CardShell
      componentTag="data.from_text"
      runId={preview.preview_id.slice(0, 8)}
      status={preview.status === "ok" ? "success" : preview.status === "unreadable" ? "blocked" : "warning"}
      index={index}
      headerRight={
        <span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${status.cls}`}>
          {status.label}
        </span>
      }
    >
      <div className="space-y-3">
        <p className="rounded-md border border-line bg-bg-0/60 px-3 py-2 text-[12px] italic text-text-mid">
          “{preview.text}”
        </p>

        {preview.rows.length > 0 && preview.columns.length > 0 && (
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full border-collapse font-mono-num text-[12px]">
              <thead>
                <tr className="bg-bg-2/60 text-text-lo">
                  {preview.columns.map((c) => (
                    <th key={c.name} className="px-3 py-1.5 text-left font-normal">
                      {c.name}
                      {c.unit && <span className="ml-1 text-accent/80">[{c.unit}]</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, r) => (
                  <motion.tr key={r} className="border-t border-line" {...item(r)}>
                    {preview.columns.map((c) => {
                      const flagged = flaggedRows.has(`${r}:${c.name}`) && row[c.name] === null;
                      return (
                        <td
                          key={c.name}
                          className={`px-3 py-1 ${
                            flagged ? "text-warn" : c.kind === "quantity" ? "text-text-hi" : "text-text-mid"
                          }`}
                        >
                          {flagged ? "?" : cell(row[c.name])}
                        </td>
                      );
                    })}
                  </motion.tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {preview.conversions.length > 0 && (
          <div>
            <div className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-text-lo">
              conversions · computed in python
            </div>
            <div className="flex flex-wrap gap-1.5">
              {preview.conversions.map((c, i) => (
                <motion.span
                  key={`${c.row}:${c.column}`}
                  {...item(i)}
                  className="inline-flex items-center gap-1 rounded-md border border-run-a/35 bg-run-a/10 px-2 py-0.5 font-mono text-[11px] text-text-hi"
                >
                  {c.raw}
                  <ArrowRight className="h-3 w-3 text-run-a" />
                  <span className="text-run-a">
                    {cell(c.value)}
                    {c.unit ? ` ${c.unit}` : ""}
                  </span>
                </motion.span>
              ))}
            </div>
          </div>
        )}

        {preview.issues.length > 0 && (
          <div className="space-y-1 rounded-md border border-warn/35 bg-warn/[0.07] px-3 py-2">
            {preview.issues.map((issue, i) => (
              <motion.div
                key={i}
                {...item(i)}
                className="flex items-start gap-1.5 font-mono text-[11px] text-warn"
              >
                <CircleAlert className="mt-0.5 h-3 w-3 shrink-0" />
                <span>
                  {typeof issue.row === "number" && preview.rows[issue.row] && (
                    <span className="text-text-mid">row {issue.row + 1} · </span>
                  )}
                  {issue.reason}
                </span>
              </motion.div>
            ))}
            <div className="pt-1 text-[11px] text-text-lo">
              Flagged values stay missing. Nothing is guessed.
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onEdit}
            disabled={confirming}
            className="inline-flex items-center gap-1 rounded-md border border-line bg-bg-2 px-3 py-1.5 font-mono text-[11px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent disabled:opacity-50"
          >
            <PencilLine className="h-3.5 w-3.5" />
            Edit
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={confirming || preview.status === "unreadable"}
            className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 font-mono text-[11px] font-semibold text-bg-0 transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Check className="h-3.5 w-3.5" />
            {confirming ? "Saving…" : "Confirm table"}
          </button>
        </div>
      </div>
    </CardShell>
  );
}
