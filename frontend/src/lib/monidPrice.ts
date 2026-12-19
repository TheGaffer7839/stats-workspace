/** Both documented receipt shapes accepted by the server's free-only guard.
 * Do not treat an unknown price, base fee or tiered plan as free. */
export function freePrice(price: unknown): boolean {
  if (!price || typeof price !== "object") return false;
  const p = price as Record<string, unknown>;
  if (p.type !== "PER_CALL" && p.type !== "PER_RESULT") return false;
  if (p.flatFee != null && p.flatFee !== false && p.flatFee !== 0) return false;
  if (p.tiers != null && !(Array.isArray(p.tiers) && p.tiers.length === 0)) return false;
  if (typeof p.amount === "number") return p.amount === 0 && p.currency === "USD";
  if (!p.amount || typeof p.amount !== "object") return false;
  const a = p.amount as Record<string, unknown>;
  return a.value === 0 && a.currency === "USD";
}
