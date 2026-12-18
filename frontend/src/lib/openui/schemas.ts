import { markReactive, type StateField } from "@openuidev/lang-core";
import { z } from "zod/v4";

function reactiveSchema<T extends z.ZodType>(
  schema: T
): z.ZodType<StateField<z.infer<T>>> {
  markReactive(schema);
  return schema as unknown as z.ZodType<StateField<z.infer<T>>>;
}

export const QueryPayloadSchema = z.record(z.string(), z.unknown());

export const InsightCardSchema = z.object({
  result: QueryPayloadSchema.describe(
    "Result object from get_result or rerun Query. Never pass hardcoded numeric values."
  ),
  interpretation: QueryPayloadSchema.optional().describe(
    "Optional output from interpret(run_id) Query."
  ),
  ghostResult: QueryPayloadSchema.optional().describe(
    "Optional baseline/parent Result object from get_result Query."
  ),
  span: z
    .number()
    .optional()
    .describe("12-column grid span (default 12)."),
});

export const CompareGroupsSchema = z.object({
  result: QueryPayloadSchema.describe(
    "Result object from get_result or rerun Query."
  ),
  ghostResult: QueryPayloadSchema.optional().describe(
    "Optional parent Result object to render as a 25%-opacity ghost overlay."
  ),
  dataRef: z
    .literal("observations")
    .optional()
    .describe('Result.data key "observations", independent of CSV column names.'),
  span: z
    .number()
    .optional()
    .describe("12-column grid span (8 when paired with ParamsPanel, or 12)."),
});

export const CIRulerSchema = z.object({
  result: QueryPayloadSchema.describe(
    "Result object from get_result or rerun Query. Reads CI and estimate directly from Result."
  ),
  ghostResult: QueryPayloadSchema.optional().describe(
    "Optional parent Result object for 25%-opacity ghost ruler comparison."
  ),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const ParamsPanelSchema = z.object({
  result: QueryPayloadSchema.describe(
    "Result object from get_result or rerun Query."
  ),
  // Mark the final Zod node. optional() and describe() create new schemas.
  confidence_level: reactiveSchema(
    z.number().optional().describe("Reactive $confidence binding (0.5 to 0.999).")
  ),
  group_a: reactiveSchema(
    z.string().optional().describe("Reactive $groupA contrast label.")
  ),
  group_b: reactiveSchema(
    z.string().optional().describe("Reactive $groupB contrast label.")
  ),
  span: z
    .number()
    .optional()
    .describe("12-column grid span (default 4 when next to CompareGroups)."),
});

export const RunCompareCardSchema = z.object({
  comparison: QueryPayloadSchema.describe(
    "CompareResponse object returned by compare(a, b) Query."
  ),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const SweepCardSchema = z.object({
  result: QueryPayloadSchema.describe(
    "Result object from get_result Query. The sweep re-executes this run across a parameter range."
  ),
  param: z
    .string()
    .optional()
    .describe(
      'Parameter name to sweep, e.g. "confidence_level" or "outlier_threshold". Omit to use the first numeric parameter.'
    ),
  min: z
    .number()
    .optional()
    .describe("Sweep range minimum. A control default, never a statistic."),
  max: z
    .number()
    .optional()
    .describe("Sweep range maximum. A control default, never a statistic."),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const DataPreviewCardSchema = z.object({
  dataset: QueryPayloadSchema.optional().describe(
    "Optional dataset upload profile payload."
  ),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const DesignConfirmCardSchema = z.object({
  datasetId: z.string().optional().describe("Active dataset ID."),
  method: z.string().optional().describe("Method ID from registry."),
  sampling: z.string().optional().describe("Sampling design string."),
  confirmed: z.boolean().optional().describe("Whether design is confirmed."),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const FunctionExplorerSchema = z.object({
  family: z
    .enum(["sigmoid", "exponential", "logarithmic", "polynomial"])
    .describe("Whitelisted function family. Curve values are computed in the browser."),
  degree: z
    .number()
    .optional()
    .describe("Polynomial degree 1 to 3 (ignored for other families)."),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const AnswerCardSchema = z.object({ span: z.number().optional() });

export const ThinkingMazeSchema = z.object({
  step: z
    .enum(["understand", "find", "fetch", "check", "compute", "compose"])
    .optional()
    .describe("Current real step. Omit to follow live progress reported by the app."),
  status: z.enum(["active", "done", "failed"]).optional().describe("active = working on the step, done = finished it, failed = stopped here."),
  label: z.string().optional().describe("Plain-words override for the line under the labyrinth."),
  message: z.string().optional().describe("On failure: what went wrong and what would help, in plain words."),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const AdvancedCardSchema = z.object({
  numeric: z
    .string()
    .optional()
    .describe("Numeric column the answer is about (default: the server's first measured column)."),
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

/** Default views per data shape; the server computes every number they draw. */
export const ShapeViewSchema = z.object({
  span: z.number().optional().describe("12-column grid span (default 12)."),
});

export const COMPONENT_DESCRIPTIONS = {
  InsightCard:
    "Three-level summary card (TL;DR / Visual / Technical) displaying headline, question, hero stats, and test assumptions directly from a Result Query.",
  CompareGroups:
    "Instrument chart comparing groups (jittered strip + box plot with optional 25%-opacity ghost parent run) plus CIRuler. Use for welch_t, describe, or pearson Results.",
  CIRuler:
    "Standalone confidence interval ruler with null reference line and optional ghost parent CI. Reads estimate and CI strictly from a Result Query.",
  ParamsPanel:
    "Interactive controls panel for rerunning with updated confidence_level or group contrast. Bind confidence_level, group_a, and group_b to $variables so slider/select changes re-run the rerun Query with no LLM call.",
  RunCompareCard:
    "Side-by-side A | B | Delta comparison table from compare(a, b) Query, highlighting changed inputs and labelling non-comparable metrics.",
  SweepCard:
    "Sensitivity sweep card: draws the estimate with a CI band across a parameter range, marks the current setting, and is labelled exploratory. Sweeps never create runs or hypotheses and never count as session tests.",
  DataPreviewCard:
    "Displays uploaded dataset column profile (columns, dtypes, missingness, n).",
  DesignConfirmCard:
    "Pre-inference design gate showing method, column roles, and sampling confirmation.",
  FunctionExplorer:
    "Interactive math function explorer (sigmoid, exponential, logarithmic, polynomial) with coefficient sliders, live curve, formula and ghosted previous curve. Needs no dataset or Query.",
  AnswerCard: "Show the server-computed answer to the confirmed question, with its chart and caveats.",
  AdvancedCard:
    "Advanced mode for the active dataset: every registry method that fits its columns, phrased as plain questions, each runnable through plan, confirm and run, plus 'what's missing' cards for analyses the data is too thin for. The server picks the methods and computes every number.",
  TimeLineView:
    "Default view for data over time: the measured value per date, weekday or year as an animated line (averaged where several rows share a time point). Server-computed.",
  HeadToHeadView:
    "Default view for entities with attributes: each measure side by side for 2 to 4 entities or groups, the higher one marked. Server-computed means and n.",
  CountBarsView:
    "Default view for counts by category: one bar per category, largest first. Server-computed.",
  LeaderboardView:
    "Default view for rankings, e.g. every currency against a base: rank, change in value and volatility, with the 1 month / 6 months / 1 year window in an Adjust control. Not financial advice. Server-computed.",
  EventRatesView:
    "Default view for events: how often the event happened (share with a Wilson 95% interval) and under what conditions (rate per category, small groups marked). Server-computed.",
  ThinkingMaze:
    "Progress while the app works: a round labyrinth whose ball drops one ring inward per finished step (understand, find, fetch, check, compute, compose) and reaches the centre when the answer is ready. On failure the ball settles and the message says what is missing. Shows progress only, never numbers.",
  Grid: "12-column responsive CSS grid layout container. Children with span 8 and span 4 sit side-by-side on desktop.",
  Stack: "Vertical stack layout root organizing cards cleanly with Instrument Lab spacing.",
} as const;
