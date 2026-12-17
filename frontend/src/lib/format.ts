import type { Result, Stat } from "@/types/result";

export function formatNum(
  value: number | string | null | undefined,
  decimals = 4
): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (!Number.isFinite(value)) return "—";
  if (Number.isInteger(value) && decimals <= 2) {
    return value.toFixed(decimals);
  }
  return value.toFixed(decimals);
}

export function formatP(p: number | null | undefined): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return "—";
  if (p < 0.0001) return "<0.0001";
  return p.toFixed(4);
}

export function findStat(result: Result, name: string): Stat | undefined {
  return result.stats.find((s) => s.name === name);
}

export function statusColorClass(status: Result["status"]): string {
  switch (status) {
    case "success":
      return "border-l-ok";
    case "warning":
      return "border-l-warn";
    case "blocked":
    case "error":
      return "border-l-fail";
    default:
      return "border-l-line";
  }
}

export function truncateId(id: string, len = 8): string {
  if (id.length <= len) return id;
  return `${id.slice(0, len)}…`;
}
