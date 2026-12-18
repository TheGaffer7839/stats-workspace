import type {
  FilterOp,
  OutlierMethod,
  Preprocessing,
  PreprocessingSupport,
  TransformFn,
} from "@/types/result";
import type { MethodSpec } from "@/types/plan";

export const FILTER_OPS: FilterOp[] = ["==", "!=", "<", "<=", ">", ">=", "in"];

export const OUTLIER_METHODS: OutlierMethod[] = ["iqr", "zscore", "modified_z"];

export const TRANSFORM_FNS: TransformFn[] = [
  "log",
  "log1p",
  "sqrt",
  "standardize",
];

/** Slider bounds and defaults per outlier method. */
export const OUTLIER_BOUNDS: Record<
  OutlierMethod,
  { min: number; max: number; step: number; def: number; label: string }
> = {
  iqr: { min: 0.5, max: 3, step: 0.1, def: 1.5, label: "IQR × k" },
  zscore: { min: 1, max: 5, step: 0.1, def: 3, label: "|z| > k" },
  modified_z: {
    min: 2,
    max: 6,
    step: 0.1,
    def: 3.5,
    label: "modified |z| > k",
  },
};

export const RESAMPLE_BOUNDS = {
  min: 200,
  max: 5000,
  step: 100,
  def: 2000,
};

export function emptyPreprocessing(): Preprocessing {
  return { filters: [], outliers: null, transforms: [], resampling: null };
}

export function isPreprocessingActive(
  pp: Preprocessing | null | undefined
): boolean {
  if (!pp) return false;
  return Boolean(
    pp.filters.length > 0 ||
      pp.outliers !== null ||
      pp.transforms.length > 0 ||
      pp.resampling !== null
  );
}

/** Stable key for caches / change detection. */
export function preprocessingKey(pp: Preprocessing | null | undefined): string {
  if (!pp) return "";
  return JSON.stringify([
    pp.filters,
    pp.outliers,
    pp.transforms,
    pp.resampling,
  ]);
}

/** Human-readable pipeline description, used for provenance.preprocessing. */
export function describePreprocessing(pp: Preprocessing): string[] {
  const out: string[] = [];
  for (const f of pp.filters) {
    out.push(`filter ${f.column} ${f.op} ${f.value}`);
  }
  if (pp.outliers) {
    const cols = pp.outliers.columns.length
      ? pp.outliers.columns.join(", ")
      : "all numeric columns";
    out.push(
      `outliers ${pp.outliers.method} k=${pp.outliers.threshold} on [${cols}]`
    );
  }
  for (const t of pp.transforms) {
    out.push(`transform ${t.column} → ${t.fn}`);
  }
  if (pp.resampling) {
    out.push(
      `${pp.resampling.kind} ${pp.resampling.n_resamples} resamples` +
        (pp.resampling.seed !== null ? ` seed=${pp.resampling.seed}` : "")
    );
  }
  return out;
}

/**
 * Normalize whatever GET /methods reports as `preprocessing_support` into a
 * per-step boolean map. `null` means "not reported" (older backend).
 */
export function normalizePreprocessingSupport(
  raw: unknown
): PreprocessingSupport | null {
  if (raw === null || raw === undefined || raw === false) return null;
  if (raw === true) {
    return { filters: true, outliers: true, transforms: true, resampling: true };
  }
  if (typeof raw === "object") {
    const rec = raw as Record<string, unknown>;
    const flag = (v: unknown) => (v === undefined ? true : Boolean(v));
    return {
      filters: flag(rec.filters),
      outliers: flag(rec.outliers),
      transforms: flag(rec.transforms),
      resampling: flag(rec.resampling),
    };
  }
  return null;
}

export function methodSupportsPreprocessing(
  spec: MethodSpec | null | undefined
): PreprocessingSupport | null {
  return normalizePreprocessingSupport(spec?.preprocessing_support);
}

/**
 * Rerun rejected invalid preprocessing (HTTP 422 from the backend, or the
 * sim's own validation). `fields` maps a control path (e.g. "filters.0.value",
 * "outliers.threshold", "resampling") to the reason, so the UI can show it
 * inline on the control that caused it.
 */
export class PreprocessingRejectedError extends Error {
  readonly fields: Record<string, string>;

  constructor(fields: Record<string, string>, message?: string) {
    super(message ?? Object.values(fields).join("; "));
    this.name = "PreprocessingRejectedError";
    this.fields = fields;
  }
}

/**
 * Best-effort attribution of a backend 422 detail string to a control.
 * The contract only guarantees "422 with reason", so keyword matching is the
 * honest fallback; the sim path carries exact field paths.
 */
export function mapBackendPreprocessingError(
  detail: string
): Record<string, string> {
  const d = detail.toLowerCase();
  if (/seed/.test(d)) return { "resampling.seed": detail };
  if (/resampl|bootstrap|permutation/.test(d)) {
    return { "resampling.kind": detail };
  }
  if (/outlier|threshold|iqr|z[-_ ]?score|modified/.test(d)) {
    return { "outliers.threshold": detail };
  }
  if (/transform|\blog\b|log1p|sqrt|standard/.test(d)) {
    return { transforms: detail };
  }
  if (/filter/.test(d)) return { filters: detail };
  return { preprocessing: detail };
}