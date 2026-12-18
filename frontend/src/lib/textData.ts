import type { TextPreview } from "@/types/result";

const QUESTION_START =
  /^(what|how|is|are|does|do|did|why|which|when|who|can|could|should|would|will|compare|explore|plot|show|test|find|estimate)\b/i;
const QUANTITY =
  /\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|half|nothing|none|zero)\b/i;

/**
 * Heuristic routing only: does typed text look like data to tabulate rather
 * than a question? The backend still decides what is readable.
 */
export function looksLikeData(text: string): boolean {
  const t = text.trim();
  if (!t || /\?\s*$/.test(t) || QUESTION_START.test(t)) return false;
  const segments = t.split(/[,;\n]+/).filter((s) => QUANTITY.test(s));
  return segments.length >= 3;
}

function csvCell(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Same rows the backend stores on confirm, as CSV text for the client simulator. */
export function previewToCsv(preview: TextPreview): string {
  const names = preview.columns.map((c) => c.name);
  const lines = [names.map(csvCell).join(",")];
  for (const row of preview.rows) lines.push(names.map((n) => csvCell(row[n])).join(","));
  return lines.join("\n") + "\n";
}

export function previewSample(preview: TextPreview): { headers: string[]; rows: string[][] } {
  const headers = preview.columns.map((c) => c.name);
  return {
    headers,
    rows: preview.rows.slice(0, 8).map((r) => headers.map((h) => (r[h] === null ? "" : String(r[h])))),
  };
}
