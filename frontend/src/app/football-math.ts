export type RateCount = { n: number; wins: number; rate: number };
export type TierPoint = { id: number; label: string; above: RateCount; below: RateCount; gap: number };
export type EqualRates = { above: number; below: number; gap: number };
export type ThresholdPoint = {
  threshold: number;
  above: RateCount;
  below: RateCount;
  raw_gap: number;
  tiers: TierPoint[];
  equal: EqualRates | null;
  crossing_weight: number | null;
};
export type FootballGrid = { min: number; max: number; step: number; points: ThresholdPoint[] };
export type FootballTier = { id: number; label: string; ranks: string };
export type FootballDataset = {
  id: string;
  title: string;
  competition: string;
  season: string;
  match_count: number;
  team_match_count: number;
  metric: string;
  metric_definition: string;
  outcome_definition: string;
  tier_definition: string;
  source: string;
  source_repo: string;
  source_commit: string;
  source_files: string[];
  attribution: string;
  terms_url: string;
  media_pack_url: string;
  source_sha256: { matches: string; events: string };
  builder: string;
  built_at: string;
};
export type FootballEvidence = { dataset: FootballDataset; tiers: FootballTier[]; grid: FootballGrid };
export type FootballView = { weight: number; above: number; below: number; gap: number; leader: "above" | "below" | "tied" };
export type TierShare = { id: number; label: string; n: number; share: number };
export type FootballSide = "above" | "below";

const TIE_EPSILON = 1e-12;

// Every threshold point is computed by the backend from the pinned match log.
// The UI only looks up a cutoff and linearly blends the two rate endpoints.
export function gridPoint(grid: FootballGrid, threshold: number): ThresholdPoint {
  if (!grid.points.length || !(grid.step > 0)) throw Error("Football evidence grid is empty");
  const index = Math.round((threshold - grid.min) / grid.step);
  const point = grid.points[index];
  if (!point || Math.abs(point.threshold - threshold) > 1e-9) throw Error(`Unsupported cutoff: ${threshold}`);
  return point;
}

export function blend(point: ThresholdPoint, weight: number): FootballView {
  if (!Number.isFinite(weight)) throw Error("Adjustment weight must be finite");
  const w = Math.min(1, Math.max(0, weight));
  const equal = point.equal ?? { above: point.above.rate, below: point.below.rate, gap: point.raw_gap };
  const above = point.above.rate + w * (equal.above - point.above.rate);
  const below = point.below.rate + w * (equal.below - point.below.rate);
  const gap = above - below;
  const leader = Math.abs(gap) < TIE_EPSILON ? "tied" : gap > 0 ? "above" : "below";
  return { weight: w, above, below, gap, leader };
}

export function tierMix(point: ThresholdPoint, side: FootballSide): TierShare[] {
  const total = point[side].n;
  return point.tiers.map(tier => ({
    id: tier.id,
    label: tier.label,
    n: tier[side].n,
    share: total > 0 ? tier[side].n / total : 0,
  }));
}

export function isFootballQuestion(claim: string): boolean {
  const text = claim.toLowerCase();
  return /\b(possession|pass(?:es|ing)?[\s-]+share|complet(?:e|ed|ing)?[\s-]+(?:more[\s-]+)?pass(?:es)?)\b/.test(text)
    && /\b(win|wins|winning|won|victory|victories|points?|football|soccer|premier[\s-]+league|teams?|matches?|games?)\b/.test(text);
}

export const weightLabel = (weight: number): string => {
  const scaled = weight * 100;
  return (Math.abs(scaled - Math.round(scaled)) < 0.05 ? String(Math.round(scaled)) : scaled.toFixed(1)) + "%";
};
export const formatPct = (value: number, digits = 1): string => (value * 100).toFixed(digits) + "%";
export const formatPp = (value: number, digits = 1): string => {
  const magnitude = Math.abs(value * 100).toFixed(digits);
  if (Number(magnitude) === 0) return (0).toFixed(digits) + " pp";
  return (value > 0 ? "+" : "-") + magnitude + " pp";
};
export const formatCutoff = (value: number): string => value.toFixed(1) + "%";
