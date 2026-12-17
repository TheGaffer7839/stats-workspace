"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Database, Upload } from "lucide-react";
import type { DatasetUploadResponse } from "@/types/result";
import { CardShell } from "./CardShell";

interface DataPreviewCardProps {
  dataset: DatasetUploadResponse | null;
  filename?: string | null;
  sampleRows?: { headers: string[]; rows: string[][] } | null;
  uploading?: boolean;
  onUploadFile: (file: File) => void;
  index?: number;
}

export function DataPreviewCard({
  dataset,
  filename,
  sampleRows,
  uploading = false,
  onUploadFile,
  index = 0,
}: DataPreviewCardProps) {
  const [showSampleRows, setShowSampleRows] = useState(false);

  if (!dataset) {
    return (
      <CardShell
        componentTag="data.preview"
        runId="awaiting_csv"
        index={index}
        headerRight={
          <span className="font-mono text-[10px] uppercase tracking-wider text-text-lo">
            POST /datasets
          </span>
        }
      >
        <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-line bg-bg-0/60 px-6 py-8 text-center transition-colors hover:border-accent/60 hover:bg-bg-2/40">
          <Upload className="h-5 w-5 text-accent" />
          <div className="text-[13px] font-medium text-text-hi">
            {uploading ? "Uploading CSV to FastAPI…" : "Drop or select a CSV file to begin"}
          </div>
          <p className="max-w-md text-[12px] text-text-mid">
            Uploads multipart CSV to <span className="font-mono text-text-hi">POST /datasets</span>, profiles columns &amp; missingness, and unlocks the design confirmation gate.
          </p>
          <input
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            disabled={uploading}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onUploadFile(f);
            }}
          />
        </label>
      </CardShell>
    );
  }

  const { profile, dataset_id, dataset_hash } = dataset;

  return (
    <CardShell
      componentTag="data.preview"
      runId={dataset_id.slice(0, 8)}
      index={index}
      headerRight={
        <div className="flex items-center gap-2">
          <span
            className="font-mono-num text-[11px] text-text-mid"
            title={`SHA-256: ${dataset_hash}`}
          >
            {profile.n} rows · {profile.columns.length} cols
          </span>
          <label className="cursor-pointer rounded border border-line bg-bg-2 px-2 py-0.5 font-mono text-[10px] text-text-mid hover:border-accent/60 hover:text-accent">
            replace CSV
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              disabled={uploading}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onUploadFile(f);
              }}
            />
          </label>
        </div>
      }
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
          <div className="flex items-center gap-2">
            <Database className="h-3.5 w-3.5 text-run-a" />
            <span className="font-medium text-text-hi">
              {filename ?? "Uploaded CSV"}
            </span>
            <span className="font-mono text-[11px] text-text-lo">
              sha256:{dataset_hash.slice(0, 12)}…
            </span>
          </div>

          {sampleRows && sampleRows.rows.length > 0 && (
            <button
              type="button"
              onClick={() => setShowSampleRows((v) => !v)}
              className="inline-flex items-center gap-1 font-mono text-[11px] text-text-mid hover:text-text-hi"
            >
              {showSampleRows ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              first {sampleRows.rows.length} rows
            </button>
          )}
        </div>

        <div className="overflow-hidden rounded-lg border border-line bg-bg-0/70">
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-line bg-bg-2/70 text-[10px] uppercase text-text-lo">
              <tr>
                <th className="px-3 py-1.5 font-medium">Column</th>
                <th className="px-3 py-1.5 font-medium">Dtype</th>
                <th className="px-3 py-1.5 font-medium text-right">Missing</th>
                <th className="px-3 py-1.5 font-medium text-right">Missing %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {profile.columns.map((col) => {
                const missing = profile.missing[col] ?? 0;
                const pct = profile.n > 0 ? (missing / profile.n) * 100 : 0;
                return (
                  <tr key={col}>
                    <td className="px-3 py-1.5 font-medium text-text-hi">
                      {col}
                    </td>
                    <td className="px-3 py-1.5 text-run-a">
                      {profile.dtypes[col] ?? "unknown"}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono-num text-text-mid">
                      {missing}
                    </td>
                    <td className="px-3 py-1.5 text-right font-mono-num">
                      <span className={missing > 0 ? "text-warn" : "text-ok"}>
                        {pct.toFixed(1)}%
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {showSampleRows && sampleRows && sampleRows.rows.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-line bg-bg-0/60">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="border-b border-line bg-bg-2/50 text-[10px] text-text-lo">
                <tr>
                  {sampleRows.headers.map((h, i) => (
                    <th key={`${h}-${i}`} className="px-2.5 py-1.5 font-medium">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {sampleRows.rows.map((row, rIdx) => (
                  <tr key={rIdx}>
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="px-2.5 py-1 text-text-mid">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </CardShell>
  );
}
