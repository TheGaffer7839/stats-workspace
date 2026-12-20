"use client";

import { GitCommitHorizontal, Plus } from "lucide-react";
import type { Result } from "@/types/result";
import { formatP } from "@/lib/format";

interface SessionRailProps {
  runs: Result[];
  activeRunId: string | null;
  compareRunId: string | null;
  onSelectRun: (runId: string) => void;
  onToggleCompare: (runId: string) => void;
}

interface TreeNode {
  run: Result;
  depth: number;
}

function buildLineageList(runs: Result[]): TreeNode[] {
  const byParent = new Map<string | null, Result[]>();
  for (const run of runs) {
    const key = run.parent_id ?? null;
    const list = byParent.get(key) ?? [];
    list.push(run);
    byParent.set(key, list);
  }

  const ordered: TreeNode[] = [];
  const visited = new Set<string>();

  function visit(parentId: string | null, depth: number) {
    const children = byParent.get(parentId) ?? [];
    for (const child of children) {
      if (visited.has(child.id)) continue;
      visited.add(child.id);
      ordered.push({ run: child, depth });
      visit(child.id, depth + 1);
    }
  }

  visit(null, 0);
  for (const run of runs) {
    if (!visited.has(run.id)) {
      ordered.push({ run, depth: 0 });
    }
  }
  return ordered;
}

function statusDotClass(status: Result["status"]): string {
  switch (status) {
    case "success":
      return "bg-ok";
    case "warning":
      return "bg-warn";
    case "blocked":
    case "error":
      return "bg-fail";
    default:
      return "bg-unknown";
  }
}

export function SessionRail({
  runs,
  activeRunId,
  compareRunId,
  onSelectRun,
  onToggleCompare,
}: SessionRailProps) {
  const lineage = buildLineageList(runs);

  return (
    <aside className="flex w-[220px] shrink-0 flex-col border-r border-line bg-bg-1/75">
      <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
        <span className="font-mono text-[11px] font-medium uppercase tracking-wider text-text-lo">
          Session Rail
        </span>
        <span className="font-mono-num text-[11px] text-text-lo">
          {runs.length} {runs.length === 1 ? "node" : "nodes"}
        </span>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {lineage.length === 0 ? (
          <div className="rounded-lg border border-dashed border-line bg-bg-0/40 p-3 text-[11px] text-text-lo">
            No runs yet. Upload a CSV and confirm a design to create the first run.
          </div>
        ) : (
          lineage.map(({ run, depth }) => {
            const isActive = run.id === activeRunId;
            const isCompare = run.id === compareRunId;
            const confidence = run.params.confidence_level?.value;
            const groupA = run.params.group_a?.value;

            return (
              <div
                key={run.id}
                style={{ paddingLeft: `${Math.min(depth, 3) * 14}px` }}
                className="relative"
              >
                {depth > 0 && (
                  <span
                    aria-hidden="true"
                    className="absolute left-2 top-0 bottom-2 w-px bg-line"
                  />
                )}
                <button
                  type="button"
                  title={run.id}
                  onClick={(e) => {
                    if (e.shiftKey && run.id !== activeRunId) {
                      onToggleCompare(run.id);
                    } else {
                      onSelectRun(run.id);
                    }
                  }}
                  className={`group flex w-full flex-col gap-1 rounded-lg border px-2.5 py-2 text-left transition-colors ${
                    isActive
                      ? "border-run-a/50 bg-bg-2"
                      : isCompare
                        ? "border-run-b/50 bg-bg-2/70"
                        : "border-transparent hover:border-line hover:bg-bg-2/50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="flex items-center gap-1.5 min-w-0">
                      <span
                        className={`h-2 w-2 shrink-0 rounded-full ${
                          isActive
                            ? "bg-run-a shadow-[0_0_8px_rgba(var(--bp-rgb),0.7)]"
                            : isCompare
                              ? "bg-run-b shadow-[0_0_8px_rgba(var(--bp-rgb),0.7)]"
                              : statusDotClass(run.status)
                        }`}
                      />
                      <span className="font-mono text-[12px] font-medium text-text-hi truncate">
                        {run.id.slice(0, 8)}
                      </span>
                    </span>

                    {isActive ? (
                      <span className="rounded bg-run-a/15 px-1.5 py-0.5 font-mono text-[10px] text-run-a">
                        A
                      </span>
                    ) : isCompare ? (
                      <span className="rounded bg-run-b/15 px-1.5 py-0.5 font-mono text-[10px] text-run-b">
                        B
                      </span>
                    ) : null}
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-text-mid">
                    <span className="font-mono truncate">{run.method}</span>
                    {run.test && (
                      <span className="font-mono-num text-text-lo">
                        p={formatP(run.test.p)}
                      </span>
                    )}
                  </div>

                  {(confidence !== undefined || groupA !== undefined) && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {confidence !== undefined && (
                        <span className="rounded bg-bg-0/80 px-1.5 py-0.5 font-mono-num text-[10px] text-text-lo">
                          CI {Math.round(Number(confidence) * 100)}%
                        </span>
                      )}
                      {groupA !== undefined && (
                        <span className="rounded bg-bg-0/80 px-1.5 py-0.5 font-mono text-[10px] text-text-lo">
                          base={String(groupA)}
                        </span>
                      )}
                    </div>
                  )}
                </button>
              </div>
            );
          })
        )}
      </div>

      <div className="border-t border-line p-2.5 space-y-2">
        <button
          type="button"
          onClick={() => {
            const candidate = runs.find((r) => r.id !== activeRunId);
            if (candidate) onToggleCompare(candidate.id);
          }}
          disabled={runs.length < 2}
          className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-[11px] text-text-mid transition-colors hover:border-run-b/60 hover:text-text-hi disabled:cursor-not-allowed disabled:opacity-45"
          title={
            runs.length < 2
              ? "Rerun with tweaked parameters first, or Shift-click any run"
              : "Compare active run against another run"
          }
        >
          <Plus className="h-3.5 w-3.5" />
          compare (shift-click)
        </button>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-text-lo">
          <GitCommitHorizontal className="h-3.5 w-3.5 shrink-0" />
          <span>Click node to inspect</span>
        </div>
      </div>
    </aside>
  );
}
