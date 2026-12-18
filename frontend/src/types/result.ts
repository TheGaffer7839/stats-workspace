export type Sampling =
  | "independent"
  | "paired"
  | "repeated"
  | "not_applicable"
  | "unknown";

export type Scalar = string | number | boolean;

export type ResultStatus = "success" | "warning" | "blocked" | "error";

export interface Group {
  label: string;
  n: number;
}

export interface Variable {
  name: string;
  role: string;
  unit?: string | null;
}

export interface Design {
  sampling: Sampling;
  unit?: string | null;
  unit_id?: string | null;
  groups?: Group[] | null;
  variables: Variable[];
  confirmed: boolean;
  details?: Record<string, unknown> | null;
}

export interface Param {
  value: Scalar;
  type: string;
  min?: number | null;
  max?: number | null;
  choices?: Scalar[] | null;
  step?: number | null;
  unit?: string | null;
  editable: boolean;
}

export interface CI {
  lower: number;
  upper: number;
  level: number;
  method: string;
  bands_ref?: string | null;
}

export interface Stat {
  name: string;
  value: number | string | null;
  ci?: CI | null;
  unit?: string | null;
  note?: string | null;
  status?: string | null;
}

export interface Effect {
  name: string;
  value: number;
  ci?: CI | null;
  magnitude?: string | null;
}

export interface TestBlock {
  statistic: number;
  df?: number | null;
  p: number;
  alternative?: string | null;
  null_hypothesis?: string | null;
  p_adjusted?: number | null;
  correction?: string | null;
  hypothesis_id: string;
  family_id: string;
  correction_revision?: number | null;
  family_n?: number | null;
  session_test_count?: number | null;
}

export interface Assumption {
  check: string;
  passed: boolean | null;
  detail: string;
  consequence: string;
}

export interface Alternative {
  method: string;
  why: string;
  compatible_with_design: boolean;
}

export interface Diagnostic {
  kind: string;
  data_ref: string;
}

export interface DataIssues {
  missing_by_column: Record<string, number>;
  n_input: number;
  n_used: number;
  n_dropped: number;
  policy: string;
  warnings: string[];
  /** Per-step row accounting when preprocessing ran (n_input → n_used). */
  steps?: PreprocessingStep[] | null;
}

export type DataRow = Record<string, string | number | number[]>;

export interface DataPayload {
  kind: string;
  schema: Record<string, "string" | "number" | "array">;
  values_or_artifact_ref: DataRow[] | string;
}

export interface ViewSpec {
  component: string;
  data_ref: string;
  emphasis: "primary" | "secondary" | "detail" | string;
}

export interface Provenance {
  dataset_hash?: string | null;
  code: string;
  lib_versions: Record<string, string>;
  timestamp: string;
  preprocessing: string[];
  execution_params: Record<string, unknown>;
  seed?: number | null;
  method_version: string;
}

export interface Result {
  id: string;
  parent_id?: string | null;
  session_id: string;
  question: string;
  method: string;
  status: ResultStatus;
  error?: string | null;
  design: Design;
  params: Record<string, Param>;
  stats: Stat[];
  effect?: Effect | null;
  test?: TestBlock | null;
  assumptions: Assumption[];
  alternatives: Alternative[];
  diagnostics: Diagnostic[];
  data_issues?: DataIssues | null;
  data: Record<string, DataPayload>;
  views: ViewSpec[];
  provenance: Provenance;
}

export interface IntegrityTestEntry {
  hypothesis_id: string;
  run_id: string;
  label?: string;
  p: number;
  bonferroni: number;
  bh: number;
}

export interface IntegritySnapshot {
  family_id: string;
  correction_revision: number;
  family_n: number;
  session_test_count: number;
  tests: IntegrityTestEntry[];
  warnings: string[];
  /** Runs flagged exploratory (bootstrap/permutation, sweeps). Never counted as tests. */
  exploratory_count?: number;
}

// --- Preprocessing contract (rerun params.preprocessing, Result.data_issues,
// Result.provenance.preprocessing, POST /runs/{id}/sweep) ---

export type FilterOp = "==" | "!=" | "<" | "<=" | ">" | ">=" | "in";
export type OutlierMethod = "iqr" | "zscore" | "modified_z";
export type TransformFn = "log" | "log1p" | "sqrt" | "standardize";
export type ResamplingKind = "bootstrap" | "permutation";

export interface PreprocessingFilter {
  column: string;
  op: FilterOp;
  /** Raw UI value; numeric columns are coerced by the backend (or the sim). */
  value: string;
}

export interface PreprocessingOutliers {
  method: OutlierMethod;
  threshold: number;
  /** Empty list means "every numeric column". */
  columns: string[];
}

export interface PreprocessingTransform {
  column: string;
  fn: TransformFn;
}

export interface PreprocessingResampling {
  kind: ResamplingKind;
  n_resamples: number;
  seed: number | null;
}

export interface Preprocessing {
  filters: PreprocessingFilter[];
  outliers: PreprocessingOutliers | null;
  transforms: PreprocessingTransform[];
  resampling: PreprocessingResampling | null;
}

export interface PreprocessingStep {
  step: string;
  n_before: number;
  n_after: number;
}

export interface PreprocessingSupport {
  filters: boolean;
  outliers: boolean;
  transforms: boolean;
  resampling: boolean;
}

export interface SweepPoint {
  value: number;
  estimate: number | null;
  ci_lower: number | null;
  ci_upper: number | null;
  p: number | null;
  n_used: number;
  status: "ok" | "error";
  error?: string;
}

export interface SweepResponse {
  sweep_id: string;
  param: string;
  exploratory: true;
  points: SweepPoint[];
}

export interface CompareMetricRow {
  name: string;
  comparable: boolean;
  a?: number | string | null;
  b?: number | string | null;
  absolute_difference?: number;
}

export interface CompareResponse {
  a: Result;
  b: Result;
  metrics: CompareMetricRow[];
}

export interface DatasetProfile {
  columns: string[];
  dtypes: Record<string, string>;
  missing: Record<string, number>;
  n: number;
}

export interface DatasetUploadResponse {
  dataset_id: string;
  session_id: string;
  dataset_hash: string;
  profile: DatasetProfile;
}

/** POST /datasets/from-text: a table read from plain text, not yet a dataset. */
export interface TextPreviewColumn {
  name: string;
  source: string;
  kind: "category" | "quantity" | "text";
  unit: string | null;
  n_readable?: number;
}

export interface TextPreviewConversion {
  row: number;
  column: string;
  raw: string;
  value: number;
  unit: string | null;
  text: string;
}

export interface TextPreviewIssue {
  row?: number;
  column?: string;
  raw?: string | null;
  reason: string;
}

export interface TextPreview {
  preview_id: string;
  text: string;
  session_id: string | null;
  status: "ok" | "needs_review" | "unreadable";
  columns: TextPreviewColumn[];
  rows: Record<string, string | number | null>[];
  conversions: TextPreviewConversion[];
  issues: TextPreviewIssue[];
}

export interface TextDatasetResponse extends DatasetUploadResponse {
  units: Record<string, string>;
  source: "text";
  created: boolean;
}

export type ComponentName =
  | "insight.card"
  | "compare.groups"
  | "params.panel"
  | "run.compare"
  | "sweep.sensitivity"
  | "data.preview"
  | "design.confirm"
  | "math.function";

export interface CardSpec {
  component: ComponentName;
  result_id: string;
  data_ref?: string;
  emphasis?: "primary" | "secondary" | "detail";
  span?: 4 | 6 | 8 | 12;
  title?: string;
}
