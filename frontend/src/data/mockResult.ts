import type { IntegritySnapshot, Result } from "@/types/result";
import type { SimDataset } from "@/lib/sim";

export const MOCK_SESSION_ID = "s_mock_welch_01";
export const MOCK_DATASET_LABEL = "mock-welch-fixture.json";

const GROUP_A_VALUES = [10, 12, 14, 16];
const GROUP_B_VALUES = [6, 8, 10, 12, 14];

/**
 * The fixture rows as a flat dataset, so the preprocessing simulator can run
 * over the mock workspace too (columns match MOCK_WELCH_RESULT's variable
 * roles: value "score", group "group").
 */
export const MOCK_SIM_DATASET: SimDataset = {
  columns: ["score", "group"],
  rows: [
    ...GROUP_A_VALUES.map((v): (string | number | null)[] => [v, "Group A"]),
    ...GROUP_B_VALUES.map((v): (string | number | null)[] => [v, "Group B"]),
  ],
  numeric: { score: true, group: false },
};

const BASE_PROVENANCE = {
  dataset_hash: "8f3c2a91e4b07d6c5a12f8e90b34c1d2e5f60718293a4b5c6d7e8f901234abcd",
  code: "registry.Welch.compute@1",
  lib_versions: {
    numpy: "2.2.3",
    pandas: "2.2.3",
    scipy: "1.15.2",
    pingouin: "0.5.5",
  },
  timestamp: "2026-12-17T19:45:00Z",
  preprocessing: ["Complete cases on selected columns"],
  seed: null,
  method_version: "1",
};

const BASE_ASSUMPTIONS = [
  {
    check: "Independence",
    passed: null,
    detail: "User-confirmed design. Independence cannot be verified from values.",
    consequence: "Dependence invalidates standard errors.",
  },
  {
    check: "Finite numeric measurements",
    passed: true,
    detail: "Checked 9 complete rows.",
    consequence: "Required for numerical summaries.",
  },
  {
    check: "Normality of Group A",
    passed: true,
    detail: "Shapiro-Wilk p=0.9719 at 0.05. Small samples have low power.",
    consequence: "Skew and outliers can affect inference.",
  },
  {
    check: "Normality of Group B",
    passed: true,
    detail: "Shapiro-Wilk p=0.9672 at 0.05. Small samples have low power.",
    consequence: "Skew and outliers can affect inference.",
  },
];

const BASE_ALTERNATIVES = [
  {
    method: "describe",
    why: "Summarize each measurement without inference.",
    compatible_with_design: true,
  },
  {
    method: "mann_whitney_u",
    why: "Rank-based comparison if normality is doubted in small samples.",
    compatible_with_design: true,
  },
];

const BASE_DATA_ISSUES = {
  missing_by_column: {
    value: 0,
    group: 0,
  },
  n_input: 9,
  n_used: 9,
  n_dropped: 0,
  policy: "Complete cases on selected columns",
  warnings: [],
};

export const MOCK_WELCH_RESULT: Result = {
  id: "r_7f3a",
  parent_id: null,
  session_id: MOCK_SESSION_ID,
  question: "Does Group A differ in mean score from Group B?",
  method: "welch_t",
  status: "success",
  design: {
    sampling: "independent",
    unit: "observation",
    groups: [
      { label: "Group A", n: 4 },
      { label: "Group B", n: 5 },
    ],
    variables: [
      { name: "score", role: "value", unit: "pts" },
      { name: "group", role: "group" },
    ],
    confirmed: true,
  },
  params: {
    confidence_level: {
      value: 0.95,
      type: "number",
      choices: [0.9, 0.95, 0.99],
      min: 0.5,
      max: 0.999,
      step: 0.01,
      editable: true,
    },
    group_a: {
      value: "Group A",
      type: "string",
      choices: ["Group A", "Group B"],
      editable: true,
    },
    group_b: {
      value: "Group B",
      type: "string",
      choices: ["Group A", "Group B"],
      editable: false,
    },
    alternative: {
      value: "two-sided",
      type: "string",
      choices: ["two-sided"],
      editable: false,
    },
  },
  stats: [
    {
      name: "mean_difference",
      value: 3.0,
      unit: "pts",
      note: "Group A minus Group B",
      ci: {
        lower: -1.5304,
        upper: 7.5304,
        level: 0.95,
        method: "Welch-Satterthwaite",
      },
    },
    {
      name: "mean_a",
      value: 13.0,
      unit: "pts",
    },
    {
      name: "mean_b",
      value: 10.0,
      unit: "pts",
    },
  ],
  effect: {
    name: "Hedges g (pooled SD)",
    value: 0.9108,
    ci: {
      lower: -1.5304,
      upper: 7.5304,
      level: 0.95,
      method: "Welch-Satterthwaite",
    },
    magnitude: "large (small-n)",
  },
  test: {
    statistic: 1.5667,
    df: 6.9808,
    p: 0.1613,
    alternative: "two-sided",
    null_hypothesis: "Equal population means",
    p_adjusted: 0.1613,
    correction: "BH",
    hypothesis_id: "h_welch_ab_01",
    family_id: MOCK_SESSION_ID,
    correction_revision: 1,
    family_n: 1,
    session_test_count: 1,
  },
  assumptions: BASE_ASSUMPTIONS,
  alternatives: BASE_ALTERNATIVES,
  diagnostics: [],
  data_issues: BASE_DATA_ISSUES,
  data: {
    observations: {
      kind: "groups",
      schema: { label: "string", values: "array" },
      values_or_artifact_ref: [
        { label: "Group A", values: GROUP_A_VALUES },
        { label: "Group B", values: GROUP_B_VALUES },
      ],
    },
  },
  views: [
    {
      component: "compare.groups",
      data_ref: "observations",
      emphasis: "primary",
    },
  ],
  provenance: {
    ...BASE_PROVENANCE,
    execution_params: {
      confidence_level: 0.95,
      group_a: "Group A",
      group_b: "Group B",
    },
  },
};

// Precomputed exact SciPy Welch t-test variants so mock reruns never compute stats in JS.
const CI_BY_CONFIDENCE: Record<number, { lower: number; upper: number }> = {
  0.9: { lower: -0.6293, upper: 6.6293 },
  0.95: { lower: -1.5304, upper: 7.5304 },
  0.99: { lower: -3.7073, upper: 9.7073 },
};

const REV_CI_BY_CONFIDENCE: Record<number, { lower: number; upper: number }> = {
  0.9: { lower: -6.6293, upper: 0.6293 },
  0.95: { lower: -7.5304, upper: 1.5304 },
  0.99: { lower: -9.7073, upper: 3.7073 },
};

export function getMockRerunVariant(
  parent: Result,
  changes: Record<string, unknown>,
  nextId: string
): Result {
  const confidence = Number(
    changes.confidence_level ?? parent.params.confidence_level?.value ?? 0.95
  );
  const validConfidence = confidence in CI_BY_CONFIDENCE ? confidence : 0.95;

  const groupA = String(changes.group_a ?? parent.params.group_a?.value ?? "Group A");
  const isReversed = groupA === "Group B";
  const groupB = isReversed ? "Group A" : "Group B";

  const bounds = isReversed
    ? REV_CI_BY_CONFIDENCE[validConfidence]
    : CI_BY_CONFIDENCE[validConfidence];

  const diff = isReversed ? -3.0 : 3.0;
  const stat = isReversed ? -1.5667 : 1.5667;
  const meanA = isReversed ? 10.0 : 13.0;
  const meanB = isReversed ? 13.0 : 10.0;
  const g = isReversed ? -0.9108 : 0.9108;

  const ci = {
    lower: bounds.lower,
    upper: bounds.upper,
    level: validConfidence,
    method: "Welch-Satterthwaite",
  };

  return {
    ...parent,
    id: nextId,
    parent_id: parent.id,
    design: {
      ...parent.design,
      groups: isReversed
        ? [
            { label: "Group B", n: 5 },
            { label: "Group A", n: 4 },
          ]
        : [
            { label: "Group A", n: 4 },
            { label: "Group B", n: 5 },
          ],
    },
    params: {
      ...parent.params,
      confidence_level: {
        ...parent.params.confidence_level,
        value: validConfidence,
      },
      group_a: {
        ...parent.params.group_a,
        value: groupA,
      },
      group_b: {
        ...parent.params.group_b,
        value: groupB,
      },
    },
    stats: [
      {
        name: "mean_difference",
        value: diff,
        unit: "pts",
        note: `${groupA} minus ${groupB}`,
        ci,
      },
      { name: "mean_a", value: meanA, unit: "pts" },
      { name: "mean_b", value: meanB, unit: "pts" },
    ],
    effect: parent.effect
      ? {
          ...parent.effect,
          value: g,
          ci,
        }
      : null,
    test: parent.test
      ? {
          ...parent.test,
          statistic: stat,
        }
      : null,
    data: {
      observations: {
        kind: "groups",
        schema: { label: "string", values: "array" },
        values_or_artifact_ref: isReversed
          ? [
              { label: "Group B", values: GROUP_B_VALUES },
              { label: "Group A", values: GROUP_A_VALUES },
            ]
          : [
              { label: "Group A", values: GROUP_A_VALUES },
              { label: "Group B", values: GROUP_B_VALUES },
            ],
      },
    },
    provenance: {
      ...parent.provenance,
      timestamp: new Date().toISOString(),
      execution_params: {
        confidence_level: validConfidence,
        group_a: groupA,
        group_b: groupB,
      },
    },
  };
}

export const MOCK_INTEGRITY_SNAPSHOT: IntegritySnapshot = {
  family_id: MOCK_SESSION_ID,
  correction_revision: 1,
  family_n: 1,
  session_test_count: 1,
  tests: [
    {
      hypothesis_id: "h_welch_ab_01",
      run_id: MOCK_WELCH_RESULT.id,
      label: "Group A vs B (Welch t)",
      p: 0.1613,
      bonferroni: 0.1613,
      bh: 0.1613,
    },
  ],
  warnings: [
    "Mock fixture active: Welch t-test result loaded from local PRD §6.1 fixture.",
  ],
};
