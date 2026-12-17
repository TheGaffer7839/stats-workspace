"use client";

import { useEffect } from "react";
import { FileCode2, X } from "lucide-react";
import type { Result } from "@/types/result";

interface ProvenanceDrawerProps {
  open: boolean;
  result: Result;
  isMock: boolean;
  onClose: () => void;
}

export function ProvenanceDrawer({
  open,
  result,
  isMock,
  onClose,
}: ProvenanceDrawerProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const { provenance } = result;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-[1px]"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Provenance details"
    >
      <div
        className="flex h-full w-full max-w-[420px] flex-col border-l border-line bg-bg-1 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <div>
            <div className="flex items-center gap-2">
              <FileCode2 className="h-4 w-4 text-run-a" />
              <h2 className="text-[14px] font-semibold text-text-hi">
                Provenance · {result.id}
              </h2>
            </div>
            <p className="mt-0.5 text-[11px] text-text-mid">
              Anyone can rerun this exactly.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-line bg-bg-2 p-1.5 text-text-mid hover:text-text-hi"
            aria-label="Close provenance drawer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-[12px]">
          {isMock && (
            <div className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 font-mono text-[11px] text-warn">
              MOCK FIXTURE: Provenance metadata corresponds to the local PRD §6.1
              Welch t-test fixture.
            </div>
          )}

          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
              Dataset SHA-256
            </div>
            <div className="break-all rounded-lg border border-line bg-bg-0 px-3 py-2 font-mono text-[11px] text-text-hi">
              {provenance.dataset_hash ?? "— (in-memory / not attached)"}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-line bg-bg-0 p-3">
              <div className="font-mono text-[10px] uppercase text-text-lo">
                Code Reference
              </div>
              <div className="mt-1 font-mono text-[11px] text-run-a break-all">
                {provenance.code}
              </div>
            </div>
            <div className="rounded-lg border border-line bg-bg-0 p-3">
              <div className="font-mono text-[10px] uppercase text-text-lo">
                Seed / Version
              </div>
              <div className="mt-1 font-mono-num text-[11px] text-text-hi">
                seed: {provenance.seed ?? "—"} · v{provenance.method_version}
              </div>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
              Library Versions
            </div>
            <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-line bg-bg-0 p-3 font-mono text-[11px]">
              {Object.entries(provenance.lib_versions).map(([lib, ver]) => (
                <div key={lib} className="flex items-center justify-between">
                  <span className="text-text-mid">{lib}</span>
                  <span className="font-mono-num text-text-hi">{ver}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
              Execution Parameters
            </div>
            <pre className="overflow-x-auto rounded-lg border border-line bg-bg-0 p-3 font-mono text-[11px] text-text-hi">
              {JSON.stringify(provenance.execution_params, null, 2)}
            </pre>
          </div>

          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
              Preprocessing Pipeline
            </div>
            <ul className="space-y-1 rounded-lg border border-line bg-bg-0 p-3 font-mono text-[11px] text-text-mid">
              {provenance.preprocessing.map((step) => (
                <li key={step}>• {step}</li>
              ))}
            </ul>
          </div>

          <div className="space-y-1">
            <div className="font-mono text-[11px] uppercase tracking-wider text-text-lo">
              Timestamp (UTC)
            </div>
            <div className="font-mono-num text-[11px] text-text-mid">
              {provenance.timestamp}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
