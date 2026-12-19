import { API_BASE_URL } from "@/lib/api";

// ---------------------------------------------------------------------------
// Catalogue contract — mirrors backend/sources and the /catalogue routes.
// The server computes every grid point exactly; the client only looks up a
// threshold from the actual sampled points. No statistical estimates are invented in the browser.
// ---------------------------------------------------------------------------

export interface CatalogueParamField {
  name: string;
  /** Human type, e.g. "string", "number", "date (YYYY-MM-DD)", "string (optional)". */
  type: string;
  required: boolean;
  default: string | number | null;
}

export interface CatalogueEntry {
  id: string;
  name: string;
  domain: string;
  /** "live" (fetched at request time) or "pinned" (snapshot, never re-fetched). */
  kind: "live" | "pinned";
  description: string;
  schema: { name: string; kind: "category" | "quantity" | string; unit: string | null }[];
  primary: { numeric: string; group: string | null; outcome: string | null };
  sufficiency: { min_rows: number; note: string };
  example: string;
  provenance: {
    publisher: string;
    url?: string;
    refresh: string;
    license: string;
    snapshot?: string;
    definitions?: string;
  };
  params: CatalogueParamField[];
}

export interface CatalogueProposal {
  entry_id: string | null;
  params: Record<string, unknown>;
  why: string;
  fallback: "none" | "monid" | "text";
  matched: "rules" | "model" | "none";
}

export interface CatalogueSuggestResponse {
  proposal: CatalogueProposal;
  entries: CatalogueEntry[];
}

export interface GridSide {
  n: number;
  rate?: number | null;
  ci?: (number | null)[] | null;
}

export interface GridGroupCell {
  label: string;
  n: number;
  share_above?: number;
  rate_above?: number | null;
}

export interface CatalogueGridPoint {
  t: number;
  share_above: number;
  share_below: number;
  above: GridSide;
  below: GridSide;
  groups?: GridGroupCell[];
}

export interface CatalogueGrid {
  min: number;
  max: number;
  step: number;
  n: number;
  numeric: string;
  group: string | null;
  outcome: string | null;
  crossing_weight: number | null;
  points: CatalogueGridPoint[];
}

export interface ProfileColumn {
  n: number;
  missing: number;
  min?: number;
  max?: number;
  median?: number;
  p10?: number;
  p90?: number;
  binary?: boolean;
  share?: number;
  ci?: [number, number];
  numeric?: boolean;
  levels?: [string, number][];
}

export interface CatalogueFetchResponse {
  dataset_id: string;
  session_id: string;
  dataset_hash: string;
  source: string;
  entry: CatalogueEntry;
  units: Record<string, string>;
  profile: { n: number; columns: Record<string, ProfileColumn> };
  sufficiency: {
    ok: boolean;
    n: number;
    required_rows: number;
    note: string;
    missing: string[];
  };
  analysis: CatalogueGrid | null;
  analysis_error: string | null;
  meta: Record<string, unknown>;
}

async function catalogueJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (response.ok) return (await response.json()) as T;
  let detail = `Request failed (${response.status})`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string") detail = body.detail;
    else if (Array.isArray(body?.detail)) {
      detail = body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item)
        )
        .join("; ");
    }
  } catch {
    // keep fallback detail
  }
  throw new Error(detail);
}

export const catalogue = {
  entries(): Promise<CatalogueEntry[]> {
    return catalogueJson<{ entries: CatalogueEntry[] }>("/catalogue").then(
      (body) => body.entries
    );
  },
  suggest(question: string): Promise<CatalogueSuggestResponse> {
    return catalogueJson<CatalogueSuggestResponse>("/catalogue/suggest", {
      method: "POST",
      body: JSON.stringify({ question: question.trim() }),
    });
  },
  fetch(
    entryId: string,
    params: Record<string, unknown>,
    sessionId?: string | null,
    numeric?: string
  ): Promise<CatalogueFetchResponse> {
    if (entryId === "football-pl-2015-16" && Object.keys(params).length === 0 &&
        sessionId == null && (numeric == null || numeric === "share")) {
      return catalogueJson<CatalogueFetchResponse>("/demo/football/open", {
        method: "POST", body: JSON.stringify({}),
      });
    }
    return catalogueJson<CatalogueFetchResponse>("/catalogue/fetch", {
      method: "POST",
      body: JSON.stringify({
        entry_id: entryId,
        params,
        session_id: sessionId ?? null,
        ...(numeric ? {numeric} : {}),
      }),
    });
  },
  analyze(payload: {
    dataset_id: string;
    numeric: string;
    group?: string | null;
    outcome?: string | null;
    lo?: number | null;
    hi?: number | null;
    filter_column?: string;
    filter_value?: string;
  }, pinnedFootball = false): Promise<CatalogueGrid> {
    return catalogueJson<CatalogueGrid>(pinnedFootball ? "/demo/football/analyze" : "/catalogue/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};

// ---------------------------------------------------------------------------
// Client-side selection of server-computed samples.
// ---------------------------------------------------------------------------

export interface BlendedSide {
  n: number;
  share: number;
  rate: number | null;
  ci: [number, number] | null;
}

export interface BlendedGroup {
  label: string;
  n: number;
  shareAbove: number | null;
  rateAbove: number | null;
}

export interface ThresholdView {
  t: number;
  above: BlendedSide;
  below: BlendedSide;
  outcome: string | null;
  numeric: string;
  gap: number | null;
  leader: "above" | "below" | "tied" | null;
  groups: BlendedGroup[] | null;
}

const TIE_EPSILON = 1e-12;

/** Select an actual server-computed sample, not a fictitious interpolated
 * population. Rounding relative to zero is wrong for irregular grid origins. */
export function thresholdView(grid: CatalogueGrid, threshold: number): ThresholdView {
  if (!grid.points.length) throw Error("Grid is empty");
  const point = grid.points.reduce((a, b) =>
    Math.abs(b.t - threshold) < Math.abs(a.t - threshold) ? b : a);
  const side = (s: GridSide, share: number): BlendedSide => ({
    n: s.n, share, rate: s.rate ?? null,
    ci: s.ci?.[0] != null && s.ci?.[1] != null ? [s.ci[0], s.ci[1]] : null,
  });
  const above = side(point.above, point.share_above);
  const below = side(point.below, point.share_below);
  const gap = above.rate !== null && below.rate !== null ? above.rate - below.rate : null;
  const leader = gap === null ? null : Math.abs(gap) < TIE_EPSILON ? "tied" : gap > 0 ? "above" : "below";
  const groups = point.groups?.map(g => ({
    label: g.label, n: g.n, shareAbove: g.share_above ?? null, rateAbove: g.rate_above ?? null,
  })) ?? null;
  return { t: point.t, above, below, outcome: grid.outcome, numeric: grid.numeric, gap, leader, groups };
}

/** Default threshold: where the share above the line reaches 0.5 (the median row). */
export function medianThreshold(grid: CatalogueGrid): number {
  const pts = grid.points;
  for (const point of pts) if (point.share_above <= 0.5) return point.t;
  return pts.length ? pts[pts.length - 1].t : grid.min;
}

/** Find the first observed strict sign reversal. Compute from samples rather
 * than trusting crossing_weight in old session snapshots. A line intersection
 * is only illustrative: a threshold partitions discrete observations. */
export function crossingBracket(grid: CatalogueGrid): { before: number; after: number; estimated: number } | null {
  const gap = (p: CatalogueGridPoint) => p.above.rate != null && p.below.rate != null
    ? p.above.rate - p.below.rate : null;
  let previous: { t: number; gap: number } | null = null;
  for (const p of grid.points) {
    const g = gap(p);
    if (g === null) { previous = null; continue; }
    if (Math.abs(g) < TIE_EPSILON) continue;
    if (previous && previous.gap * g < 0) {
      return {before: previous.t, after: p.t,
        estimated: previous.t + (p.t - previous.t) * previous.gap / (previous.gap - g)};
    }
    previous = {t: p.t, gap: g};
  }
  return null;
}
export function crossingThreshold(grid: CatalogueGrid): number | null {
  return crossingBracket(grid)?.estimated ?? null;
}

// ---------------------------------------------------------------------------
// Formatting
// ---------------------------------------------------------------------------

export const fmtRate = (value: number, digits = 1): string =>
  (value * 100).toFixed(digits) + "%";

export const fmtPp = (value: number, digits = 1): string => {
  const magnitude = (Math.abs(value) * 100).toFixed(digits);
  if (Number(magnitude) === 0) return (0).toFixed(digits) + " pp";
  return (value > 0 ? "+" : "-") + magnitude + " pp";
};

export const fmtValue = (value: number): string => {
  const abs = Math.abs(value);
  if (abs >= 10000) return value.toLocaleString("en-US", { maximumFractionDigits: 1 });
  if (abs >= 1000) return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return value.toFixed(abs >= 100 ? 1 : abs >= 1 ? 2 : 3).replace(/0+$/, "").replace(/\.$/, "");
};

/** A sampled narrow range (FX, for example) needs more precision than a
 * generic two-decimal formatter. Display enough digits to distinguish adjacent
 * samples, without altering the stored cutoff used for the calculation. */
export function fmtCutoff(grid: CatalogueGrid, value: number): string {
  const step = Math.abs(grid.step);
  const digits = Number.isFinite(step) && step > 0
    ? Math.min(10, Math.max(0, Math.ceil(-Math.log10(step)) + 1)) : 3;
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

export function columnLabel(name: string): string {
  return ({temperature_2m_mean:"Daily mean temperature",temperature_2m_max:"Daily high temperature",temperature_2m_min:"Daily low temperature",precipitation_sum:"Daily precipitation",opponent_tier:"opponent tier"} as Record<string,string>)[name] ?? name.replaceAll("_"," ");
}

/** Unit display: "celsius" → "°C", "percent" → "%", otherwise the raw unit. */
export const fmtUnit = (unit: string | null | undefined): string => {
  if (!unit) return "";
  if (unit === "celsius") return "°C";
  if (unit === "percent") return "%";
  return unit;
};

// ---------------------------------------------------------------------------
// Verdicts — the "kept supported / weaker / disappears / reverses /
// insufficient evidence" statement, computed deterministically by comparing
// the cutoff the question implied (the default) against where the slider is.
// Every band is spelled out in the detail text; nothing is guessed.
// ---------------------------------------------------------------------------

export type VerdictKind =
  | "supported"
  | "weaker"
  | "disappears"
  | "reverses"
  | "insufficient";

export interface Verdict {
  kind: VerdictKind;
  title: string;
  detail: string;
  caution: string | null;
}

const GAP_NOISE = 0.005; // 0.5 percentage points
const LEAD_DILUTED = 2; // weaker = less than 1/LEAD_DILUTED of the starting gap
const EVEN_SPLIT = 0.05; // share within 5 pp of even is "no side to defend"

function ciOverlap(side: BlendedSide, other: BlendedSide): boolean {
  if (!side.ci || !other.ci) return false;
  return side.ci[0] <= other.ci[1] && other.ci[0] <= side.ci[1];
}

export function verdictAt(
  grid: CatalogueGrid,
  defaultT: number,
  now: number
): Verdict {
  const base = thresholdView(grid, defaultT);
  const cur = thresholdView(grid, now);
  const atDefault = cur.t === base.t;

  if (grid.outcome) {
    const g0 = base.gap;
    const g = cur.gap;
    if (g0 === null || g === null) {
      return {
        kind: "insufficient",
        title: "Insufficient evidence",
        detail: `At a cutoff of ${fmtCutoff(grid,cur.t)} there are too few rows on one side (${cur.above.n} vs ${cur.below.n}) to rate it.`,
        caution: null,
      };
    }
    if (Math.abs(g) <= GAP_NOISE && (atDefault || Math.abs(g0) <= GAP_NOISE)) {
      return {kind: "disappears", title: "Nearly tied", detail: `At this cutoff the observed gap is ${fmtPp(g)}.`, caution: null};
    }
    if (Math.abs(g0) <= GAP_NOISE) {
      return {kind: "insufficient", title: "No starting lead", detail: `The default comparison was nearly tied; the current observed gap is ${fmtPp(g)}.`, caution: null};
    }
    if (atDefault) {
      return {
        kind: "supported",
        title: "Starting comparison",
        detail: `At the default cutoff, ${fmtRate(cur.above.rate!)} vs ${fmtRate(cur.below.rate!)} — a ${fmtPp(g0)} observed gap.`,
        caution: ciOverlap(cur.above, cur.below)
          ? "The separate 95% intervals overlap; this is a descriptive comparison, not a significance test."
          : null,
      };
    }
    const flip = Math.sign(g) !== Math.sign(g0);
    const caution = ciOverlap(cur.above, cur.below)
      ? "The separate 95% intervals overlap; this is descriptive, not a test of the difference."
      : null;
    if (Math.abs(g) <= GAP_NOISE) {
      return {kind: "disappears", title: "Disappears", detail: `The gap has closed to ${fmtPp(g)} (it started at ${fmtPp(g0)}). At this cutoff the two sides are effectively tied.`, caution};
    }
    if (flip) {
      return {
        kind: "reverses",
        title: "Reverses",
        detail: `At ${fmtCutoff(grid,cur.t)} the sides exchange places: ${fmtRate(cur.above.rate!)} vs ${fmtRate(cur.below.rate!)} (the start was ${fmtPp(g0)} the other way). The observed lead reverses relative to the default.`,
        caution,
      };
    }
    if (Math.abs(g) < Math.abs(g0) / LEAD_DILUTED) {
      return {
        kind: "weaker",
        title: "Weaker",
        detail: `The lead survives but is under half of the start: ${fmtPp(g)} vs ${fmtPp(g0)} at ${fmtCutoff(grid,base.t)}.`,
        caution,
      };
    }
    return {
      kind: "supported",
      title: "Stays supported",
      detail: `The same side still leads: ${fmtRate(cur.above.rate!)} vs ${fmtRate(cur.below.rate!)} — ${fmtPp(g)} against ${fmtPp(g0)} at the start.`,
      caution,
    };
  }

  // No outcome column: defend the balance of rows instead of a rate gap.
  const s0 = base.above.share - 0.5;
  const s = cur.above.share - 0.5;
  if (Math.abs(s0) < EVEN_SPLIT) {
    return {
      kind: Math.abs(s) <= EVEN_SPLIT ? "disappears" : "supported",
      title: Math.abs(s) <= EVEN_SPLIT ? "Nearly even split" : s > 0 ? "Most observations are above" : "Most observations are below",
      detail: `At this cutoff, ${fmtRate(cur.above.share)} of observed values are at or above the line. This describes the distribution, not a causal comparison.`,
      caution: null,
    };
  }
  if (atDefault) {
    return {
      kind: "supported",
      title: "Stays supported",
      detail: `No move yet: at ${fmtCutoff(grid,base.t)} ${fmtRate(base.above.share)} of the rows sit above the line.`,
      caution: null,
    };
  }
  if (Math.sign(s) !== Math.sign(s0)) {
    return {
      kind: "reverses",
      title: "Reverses",
      detail: `The majority crosses the line at ${fmtCutoff(grid,cur.t)}: now ${fmtRate(cur.above.share)} of rows are above (it was ${fmtRate(base.above.share)}).`,
      caution: null,
    };
  }
  if (Math.abs(s) <= EVEN_SPLIT) {
    return {
      kind: "disappears",
      title: "Disappears",
      detail: `The row balance has become almost even (${fmtRate(cur.above.share)} above). The "mostly above/below" reading no longer holds.`,
      caution: null,
    };
  }
  if (Math.abs(s) < Math.abs(s0) / LEAD_DILUTED) {
    return {
      kind: "weaker",
      title: "Weaker",
      detail: `The balance is thinner than half of the start: ${fmtRate(cur.above.share)} above vs ${fmtRate(base.above.share)} at ${fmtCutoff(grid,base.t)}.`,
      caution: null,
    };
  }
  return {
    kind: "supported",
    title: "Stays supported",
    detail: `Still mostly on one side: ${fmtRate(cur.above.share)} of rows above the line (started at ${fmtRate(base.above.share)}).`,
    caution: null,
  };
}

// ---------------------------------------------------------------------------
// Snapshot store — sessionStorage only. The dataset itself lives server-side
// (dataset_id); this is the receipt: what was asked, what was fetched, and
// the grid, so /source can deep-link without re-fetching live endpoints.
// ---------------------------------------------------------------------------

// Catalogue fetches return the headline profile; pasted-text datasets return
// the plain DatasetProfile (column names + dtypes). The page only reads `n`.
export type SnapshotProfile =
  | { n: number; columns: Record<string, ProfileColumn> }
  | { n: number; columns: string[] };

export interface SourceSnapshot {
  origin: "catalogue" | "text" | "demo" | "monid";
  entry: CatalogueEntry | null;
  question: string | null;
  why: string | null;
  dataset_id: string;
  session_id: string;
  dataset_hash: string;
  source: string;
  units: Record<string, string>;
  profile: SnapshotProfile;
  sufficiency: CatalogueFetchResponse["sufficiency"] | null;
  analysis: CatalogueGrid | null;
  analysis_error: string | null;
  meta: Record<string, unknown>;
  comparison?: import("../app/EntityComparison").EntityData | null;
}

const SNAP_PREFIX = "breakpoint.source.";

export function saveSourceSnapshot(snap: SourceSnapshot): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(SNAP_PREFIX + snap.dataset_id, JSON.stringify(snap));
  } catch {
    // Quota/privacy mode: the page still works for this visit.
  }
}

export function loadSourceSnapshot(datasetId: string): SourceSnapshot | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(SNAP_PREFIX + datasetId);
    return raw ? (JSON.parse(raw) as SourceSnapshot) : null;
  } catch {
    return null;
  }
}

/** A cached or pinned record may omit a URL. Never crash or fabricate a link. */
export function sourceEndpoint(url: unknown): {href:string;label:string}|null {
  if(typeof url!=="string")return null;
  try {
    const parsed = new URL(url);
    if(!["https:","http:"].includes(parsed.protocol)||parsed.username||parsed.password)return null;
    return {href:parsed.href,label:parsed.hostname};
  } catch { return null; }
}
