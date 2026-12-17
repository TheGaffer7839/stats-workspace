"use client";

import { Command, Download, FlaskConical, Radio, Sparkles } from "lucide-react";

interface TopBarProps {
  datasetLabel: string;
  runCount: number;
  testCount: number;
  isMock: boolean;
  hasActiveRun: boolean;
  onToggleMockMode: () => void;
  onOpenProvenance: () => void;
  onExportJson: () => void;
  onFocusCommandBar: () => void;
}

export function TopBar({
  datasetLabel,
  runCount,
  testCount,
  isMock,
  hasActiveRun,
  onToggleMockMode,
  onOpenProvenance,
  onExportJson,
  onFocusCommandBar,
}: TopBarProps) {
  return (
    <header className="flex h-11 shrink-0 items-center justify-between border-b border-line bg-bg-1/90 px-4 backdrop-blur-sm">
      <div className="flex items-center gap-3 min-w-0">
        <span className="flex items-center gap-2 text-[13px] font-medium text-text-hi">
          <span
            className="inline-block h-2 w-2 rotate-45 bg-accent"
            aria-hidden="true"
          />
          <span className="tracking-tight">session:</span>
          <span className="font-mono text-[12px] text-text-mid truncate max-w-[240px]">
            {datasetLabel}
          </span>
        </span>

        <span className="text-text-lo text-[12px]" aria-hidden="true">
          ·
        </span>

        <span className="font-mono-num text-[12px] text-text-mid whitespace-nowrap">
          {runCount} {runCount === 1 ? "run" : "runs"} · {testCount}{" "}
          {testCount === 1 ? "test" : "tests"}
        </span>

        <button
          type="button"
          onClick={onToggleMockMode}
          className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px] font-medium tracking-wide transition-colors ${
            isMock
              ? "border-warn/40 bg-warn/10 text-warn hover:bg-warn/20"
              : "border-ok/40 bg-ok/10 text-ok hover:bg-ok/20"
          }`}
          title={
            isMock
              ? "Mock fixture active. Click to switch to FastAPI backend (http://localhost:8000)."
              : "Connected to FastAPI backend (http://localhost:8000). Click to preview mock fixture."
          }
        >
          {isMock ? (
            <>
              <FlaskConical className="h-3 w-3" />
              MOCK DATA
            </>
          ) : (
            <>
              <Radio className="h-3 w-3" />
              LIVE API
            </>
          )}
        </button>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={!hasActiveRun}
          onClick={onOpenProvenance}
          className="rounded-md border border-line bg-bg-2/70 px-2.5 py-1 font-mono text-[11px] text-text-mid transition-colors hover:border-text-lo hover:text-text-hi disabled:cursor-not-allowed disabled:opacity-45"
        >
          Provenance ›
        </button>
        <button
          type="button"
          disabled={!hasActiveRun}
          onClick={onExportJson}
          className="inline-flex items-center gap-1.5 rounded-md border border-line bg-bg-2/70 px-2.5 py-1 text-[12px] text-text-mid transition-colors hover:border-text-lo hover:text-text-hi disabled:cursor-not-allowed disabled:opacity-45"
          title="Download active Result JSON"
        >
          <Download className="h-3.5 w-3.5" />
          Export
        </button>
        <button
          type="button"
          onClick={onFocusCommandBar}
          className="inline-flex items-center gap-1 rounded-md border border-line bg-bg-2/70 px-2 py-1 font-mono text-[11px] text-text-mid transition-colors hover:border-accent/60 hover:text-accent"
          title="Focus command bar"
        >
          <Sparkles className="h-3 w-3 text-accent" />
          <Command className="h-3 w-3" />K
        </button>
      </div>
    </header>
  );
}
