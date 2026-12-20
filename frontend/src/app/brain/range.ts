export function limits(min: number, max: number) {
  const clamp = (n: number) => Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : min;
  const width = max - min;
  // A whole-number span gets integral steps when possible. Always reach both ends.
  const step = Number.isInteger(min) && Number.isInteger(max) && width <= 200 ? 1 : width / 100 || 1;
  return {step, clamp, mid: clamp(min + Math.round(width / (2 * step)) * step)};
}
