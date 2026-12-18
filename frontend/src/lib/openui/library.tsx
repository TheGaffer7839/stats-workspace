"use client";

import React, { createContext, useContext } from "react";
import {
  createLibrary,
  defineComponent,
  useIsQueryLoading,
  useStateField,
  useTriggerAction,
  type ComponentRenderProps,
} from "@openuidev/react-lang";
import { z } from "zod/v4";
import type {
  CompareResponse,
  DatasetUploadResponse,
  Design,
  IntegritySnapshot,
  Preprocessing,
  PreprocessingStep,
  PreprocessingSupport,
  Result,
  Scalar,
  SweepResponse,
} from "@/types/result";
import type {
  InterpretationState,
  MethodSpec,
  Plan,
  PlanConfirmation,
} from "@/types/plan";
import type { createBackendToolProvider } from "./tools";
import { findStat } from "@/lib/format";
import { CardShell } from "@/components/instruments/CardShell";
import { AnswerCard } from "@/components/advanced/AnswerCard";
import { AdvancedPanel } from "@/components/advanced/AdvancedPanel";
import { DefaultView } from "@/components/advanced/ShapeViews";
import type { ViewKind } from "@/lib/advanced";
import { CIRuler as BaseCIRuler } from "@/components/instruments/CIRuler";
import { CompareGroups as BaseCompareGroups } from "@/components/instruments/CompareGroups";
import { DataPreviewCard as BaseDataPreviewCard } from "@/components/instruments/DataPreviewCard";
import {
  DesignConfirmCard as BaseDesignConfirmCard,
  type ManualRunPayload,
} from "@/components/instruments/DesignConfirmCard";
import { FunctionExplorer as BaseFunctionExplorer } from "@/components/instruments/FunctionExplorer";
import { InsightCard as BaseInsightCard } from "@/components/instruments/InsightCard";
import { ParamsPanel as BaseParamsPanel } from "@/components/instruments/ParamsPanel";
import { RunCompareCard as BaseRunCompareCard } from "@/components/instruments/RunCompareCard";
import {
  SweepCard as BaseSweepCard,
  type SweepParamOption,
} from "@/components/instruments/SweepCard";
import {
  AnswerCardSchema,
  AdvancedCardSchema,
  ShapeViewSchema,
  CIRulerSchema,
  COMPONENT_DESCRIPTIONS,
  CompareGroupsSchema,
  DataPreviewCardSchema,
  DesignConfirmCardSchema,
  FunctionExplorerSchema,
  InsightCardSchema,
  ParamsPanelSchema,
  RunCompareCardSchema,
  SweepCardSchema,
  ThinkingMazeSchema,
} from "./schemas";
import { ThinkingMaze, ThinkingMazeLive } from "@/components/thinking";

export interface OpenUIHostContextValue {
  source: ReturnType<typeof createBackendToolProvider>;
  onActiveRun: (id: string) => void;
  isMock: boolean;
  integrity: IntegritySnapshot;
  dataset: DatasetUploadResponse | null;
  datasetFilename: string | null;
  sampleRows: { headers: string[]; rows: string[][] } | null;
  confirmedDesign: {
    method: string;
    question: string;
    design: Design;
  } | null;
  pinnedRunId: string | null;
  compareRunId: string | null;
  onUploadFile: (file: File) => void;
  onConfirmAndRun: (payload: ManualRunPayload) => void;
  methods: MethodSpec[] | null;
  plan: Plan | null;
  planning: boolean;
  planRejection: string[] | null;
  onConfirmPlan: (planId: string, body: PlanConfirmation) => void;
  interpretation: (runId: string) => InterpretationState | null;
  onCloseExplorer?: () => void;
  onHostRerun: (
    params: Record<string, Scalar>,
    preprocessing?: Preprocessing
  ) => void;
  onPinCompare: () => void;
  onCloseCompare: () => void;
  // Preprocessing contract state (host-driven; not LLM-reactive).
  preprocessing: Preprocessing;
  onPreprocessingChange: (pp: Preprocessing) => void;
  preprocessingErrors: Record<string, string>;
  preprocessingSteps: PreprocessingStep[] | null;
  preprocessingStepsLive: boolean;
  datasetColumns: string[] | null;
  numericDatasetColumns: string[] | null;
  preprocessingSupportFor: (method: string) => PreprocessingSupport | null;
  // Sensitivity sweep.
  sweepParamOptions: (result: Result) => SweepParamOption[];
  sweepCurrentValueFor: (result: Result, param: string) => number | null;
  runSweep: (
    runId: string,
    param: string,
    values: number[]
  ) => Promise<SweepResponse>;
}

const OpenUIHostContext = createContext<OpenUIHostContextValue | null>(null);

export const OpenUIHostProvider = OpenUIHostContext.Provider;

function isResultLike(val: unknown): val is Result {
  if (!val || typeof val !== "object") return false;
  const candidate = val as Partial<Result>;
  return (
    typeof candidate.id === "string" &&
    typeof candidate.method === "string" &&
    Array.isArray(candidate.stats) &&
    Boolean(candidate.design)
  );
}

function isCompareLike(val: unknown): val is CompareResponse {
  if (!val || typeof val !== "object") return false;
  const candidate = val as Partial<CompareResponse>;
  return (
    isResultLike(candidate.a) &&
    isResultLike(candidate.b) &&
    Array.isArray(candidate.metrics)
  );
}

function SkeletonCard({ tag }: { tag: string }) {
  return (
    <div className="rounded-[10px] border border-line bg-bg-1 p-4 animate-pulse space-y-3">
      <div className="font-mono text-[11px] text-text-lo">
        {tag} · hydrating query…
      </div>
      <div className="h-5 w-2/3 rounded bg-bg-2" />
      <div className="h-24 w-full rounded bg-bg-2/70" />
    </div>
  );
}

function spanClass(span?: number, fallback = 12): string {
  const s = span ?? fallback;
  if (s <= 4) return "col-span-12 xl:col-span-4";
  if (s <= 6) return "col-span-12 xl:col-span-6";
  if (s <= 8) return "col-span-12 xl:col-span-8";
  return "col-span-12";
}

function OpenUIInsightCard({
  props,
}: ComponentRenderProps<z.infer<typeof InsightCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  const result = isResultLike(props.result) ? host?.source.result(props.result.id) : undefined;
  if (!result) {
    return (
      <div className={spanClass(props.span, 12)}>
        <SkeletonCard tag="insight.card" />
      </div>
    );
  }

  const ghostResult = isResultLike(props.ghostResult)
    ? host?.source.result(props.ghostResult.id)
    : null;
  const integrityEntry = result.test
    ? host?.integrity.tests.find(
        (t) => t.hypothesis_id === result.test?.hypothesis_id
      ) ?? null
    : null;

  return (
    <div className={spanClass(props.span, 12)}>
      <BaseInsightCard
        result={result}
        ghostResult={ghostResult}
        integrityEntry={integrityEntry}
        interpretation={host?.interpretation(result.id) ?? null}
        isMock={host?.isMock ?? false}
        index={0}
      />
    </div>
  );
}

function OpenUICompareGroups({
  props,
}: ComponentRenderProps<z.infer<typeof CompareGroupsSchema>>) {
  const host = useContext(OpenUIHostContext);
  const result = isResultLike(props.result) ? host?.source.result(props.result.id) : undefined;
  if (!result) {
    return (
      <div className={spanClass(props.span, 8)}>
        <SkeletonCard tag="compare.groups" />
      </div>
    );
  }

  const ghostResult = isResultLike(props.ghostResult)
    ? host?.source.result(props.ghostResult.id)
    : null;

  return (
    <div className={spanClass(props.span, 8)}>
      <BaseCompareGroups
        result={result}
        dataRef={props.dataRef ?? "observations"}
        ghostResult={ghostResult}
        isMock={host?.isMock ?? false}
        index={1}
      />
    </div>
  );
}

function OpenUICIRuler({
  props,
}: ComponentRenderProps<z.infer<typeof CIRulerSchema>>) {
  const host = useContext(OpenUIHostContext);
  const result = isResultLike(props.result) ? host?.source.result(props.result.id) : undefined;
  if (!result) {
    return (
      <div className={spanClass(props.span, 12)}>
        <SkeletonCard tag="ci.ruler" />
      </div>
    );
  }

  const ghost = isResultLike(props.ghostResult) ? host?.source.result(props.ghostResult.id) : null;
  const diffStat = findStat(result, "mean_difference") ?? findStat(result, "r");
  const ghostDiffStat = ghost
    ? findStat(ghost, "mean_difference") ?? findStat(ghost, "r")
    : undefined;

  if (typeof diffStat?.value !== "number") {
    return null;
  }

  return (
    <div className={spanClass(props.span, 12)}>
      <CardShell
        componentTag="ci.ruler"
        runId={result.id.slice(0, 8)}
        status={result.status}
        isMock={host?.isMock ?? false}
      >
        <BaseCIRuler
          value={diffStat.value}
          ci={diffStat.ci}
          nullValue={0}
          unit={diffStat.unit}
          ghost={
            typeof ghostDiffStat?.value === "number"
              ? {
                  value: ghostDiffStat.value,
                  ci: ghostDiffStat.ci,
                  label: ghost?.id.slice(0, 8),
                }
              : null
          }
        />
      </CardShell>
    </div>
  );
}

function OpenUIParamsPanel({
  props,
}: ComponentRenderProps<z.infer<typeof ParamsPanelSchema>>) {
  const host = useContext(OpenUIHostContext);
  const isQueryLoading = useIsQueryLoading();
  const triggerAction = useTriggerAction();

  const confField = useStateField("confidence_level", props.confidence_level);
  const groupAField = useStateField("group_a", props.group_a);
  const groupBField = useStateField("group_b", props.group_b);

  const result = isResultLike(props.result) ? host?.source.result(props.result.id) : undefined;
  const onActiveRun = host?.onActiveRun;
  React.useEffect(() => {
    if (result) onActiveRun?.(result.id);
  }, [result, onActiveRun]);
  if (!result) {
    return (
      <div className={spanClass(props.span, 4)}>
        <SkeletonCard tag="params.panel" />
      </div>
    );
  }

  const controlledValues: Partial<Record<string, Scalar>> = {};
  if (confField.isReactive && typeof confField.value === "number") {
    controlledValues.confidence_level = confField.value;
  }
  if (groupAField.isReactive && typeof groupAField.value === "string") {
    controlledValues.group_a = groupAField.value;
  }
  if (groupBField.isReactive && typeof groupBField.value === "string") {
    controlledValues.group_b = groupBField.value;
  }

  const handleParamChange = (
    key: string,
    value: Scalar,
    allDraft: Record<string, Scalar>
  ) => {
    if (key === "confidence_level" && confField.isReactive) {
      confField.setValue(Number(value));
      return;
    }
    if (
      (key === "group_a" || key === "group_b" || key === "swap_groups") &&
      groupAField.isReactive &&
      groupBField.isReactive
    ) {
      groupAField.setValue(String(allDraft.group_a));
      groupBField.setValue(String(allDraft.group_b));
      return;
    }
    host?.onHostRerun(allDraft);
  };

  return (
    <div className={`${spanClass(props.span, 4)} flex`}>
      <BaseParamsPanel
        key={result.id}
        result={result}
        isMock={host?.isMock ?? false}
        isRerunning={isQueryLoading}
        isPinnedCompare={
          host?.pinnedRunId === result.id || host?.compareRunId !== null
        }
        controlledValues={controlledValues}
        onParamChange={handleParamChange}
        onRerun={(changed, pp) => host?.onHostRerun(changed, pp)}
        onPinCompare={() => {
          triggerAction("Pin & compare", undefined, {
            type: "pin_compare",
            params: { run_id: result.id },
          });
          host?.onPinCompare();
        }}
        methodSpec={host?.methods?.find((m) => m.id === result.method) ?? null}
        preprocessing={host?.preprocessing}
        onPreprocessingChange={host?.onPreprocessingChange}
        preprocessingSupport={
          host ? host.preprocessingSupportFor(result.method) : null
        }
        preprocessingErrors={host?.preprocessingErrors ?? {}}
        preprocessingSteps={host?.preprocessingSteps ?? null}
        preprocessingStepsLive={host?.preprocessingStepsLive ?? false}
        datasetColumns={host?.datasetColumns ?? null}
        numericDatasetColumns={host?.numericDatasetColumns ?? null}
      />
    </div>
  );
}

function OpenUIRunCompareCard({
  props,
}: ComponentRenderProps<z.infer<typeof RunCompareCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  if (!isCompareLike(props.comparison)) {
    return null;
  }
  const comparison = host?.source.comparison(props.comparison.a.id, props.comparison.b.id);
  if (!comparison || comparison.a.id === comparison.b.id) {
    return null;
  }

  return (
    <div className={spanClass(props.span, 12)}>
      <BaseRunCompareCard
        comparison={comparison}
        isMock={host?.isMock ?? false}
        onClose={() => host?.onCloseCompare()}
      />
    </div>
  );
}

function OpenUIDataPreviewCard({
  props,
}: ComponentRenderProps<z.infer<typeof DataPreviewCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  const ds = host?.dataset ?? null;
  if (!host) return null;

  return (
    <div className={spanClass(props.span, 12)}>
      <BaseDataPreviewCard
        dataset={ds}
        filename={host.datasetFilename}
        sampleRows={host.sampleRows}
        onUploadFile={host.onUploadFile}
      />
    </div>
  );
}

function OpenUIDesignConfirmCard({
  props,
}: ComponentRenderProps<z.infer<typeof DesignConfirmCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  if (!host?.dataset) return null;

  return (
    <div className={spanClass(props.span, 12)}>
      <BaseDesignConfirmCard
        datasetId={host.dataset.dataset_id}
        profile={host.dataset.profile}
        methods={host.methods}
        plan={host.plan}
        planning={host.planning}
        planRejection={host.planRejection}
        confirmedDesign={host.confirmedDesign}
        onConfirmPlan={host.onConfirmPlan}
        onConfirmAndRun={host.onConfirmAndRun}
      />
    </div>
  );
}

function OpenUIFunctionExplorer({
  props,
}: ComponentRenderProps<z.infer<typeof FunctionExplorerSchema>>) {
  const host = useContext(OpenUIHostContext);
  return (
    <div className={spanClass(props.span, 12)}>
      <BaseFunctionExplorer
        family={props.family}
        degree={props.degree}
        onClose={host?.onCloseExplorer}
      />
    </div>
  );
}

function OpenUISweepCard({
  props,
}: ComponentRenderProps<z.infer<typeof SweepCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  const result = isResultLike(props.result) ? host?.source.result(props.result.id) : undefined;
  if (!result || !host) {
    return (
      <div className={spanClass(props.span, 12)}>
        <SkeletonCard tag="sweep.sensitivity" />
      </div>
    );
  }
  return (
    <div className={spanClass(props.span, 12)}>
      <BaseSweepCard
        key={result.id}
        result={result}
        paramOptions={host.sweepParamOptions(result)}
        currentValueFor={(param) => host.sweepCurrentValueFor(result, param)}
        runSweep={host.runSweep}
        isMock={host.isMock}
        index={4}
        initialParam={props.param}
        initialMin={props.min}
        initialMax={props.max}
      />
    </div>
  );
}

function OpenUIAnswerCard({ props }: ComponentRenderProps<z.infer<typeof AnswerCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  if (!host?.dataset || !host.confirmedDesign?.question || host.isMock) return null;
  return (
    <div className={spanClass(props.span, 12)}>
      <AnswerCard datasetId={host.dataset.dataset_id} question={host.confirmedDesign.question} lab />
    </div>
  );
}

function OpenUIAdvancedCard({
  props,
}: ComponentRenderProps<z.infer<typeof AdvancedCardSchema>>) {
  const host = useContext(OpenUIHostContext);
  if (!host?.dataset || host.isMock) return null;
  return (
    <div className={spanClass(props.span, 12)}>
      <AdvancedPanel
        key={host.dataset.dataset_id}
        datasetId={host.dataset.dataset_id}
        sessionId={host.dataset.session_id}
        numeric={props.numeric ?? null}
        tone="lab"
      />
    </div>
  );
}

export const AnswerCardComponent = defineComponent({
  name: "AnswerCard",
  description: COMPONENT_DESCRIPTIONS.AnswerCard,
  props: AnswerCardSchema,
  component: (renderProps) => <OpenUIAnswerCard {...renderProps} />,
});

export const AdvancedCardComponent = defineComponent({
  name: "AdvancedCard",
  description: COMPONENT_DESCRIPTIONS.AdvancedCard,
  props: AdvancedCardSchema,
  component: (renderProps) => <OpenUIAdvancedCard {...renderProps} />,
});

function OpenUIShapeView({ props, view }: ComponentRenderProps<z.infer<typeof ShapeViewSchema>> & { view: ViewKind }) {
  const host = useContext(OpenUIHostContext);
  if (!host?.dataset || host.isMock) return null;
  return (
    <div className={spanClass(props.span, 12)}>
      <DefaultView datasetId={host.dataset.dataset_id} question={host.confirmedDesign?.question ?? null} view={view} lab />
    </div>
  );
}

export const TimeLineViewComponent = defineComponent({
  name: "TimeLineView",
  description: COMPONENT_DESCRIPTIONS.TimeLineView,
  props: ShapeViewSchema,
  component: (renderProps) => <OpenUIShapeView {...renderProps} view="line" />,
});

export const HeadToHeadViewComponent = defineComponent({
  name: "HeadToHeadView",
  description: COMPONENT_DESCRIPTIONS.HeadToHeadView,
  props: ShapeViewSchema,
  component: (renderProps) => <OpenUIShapeView {...renderProps} view="head_to_head" />,
});

export const CountBarsViewComponent = defineComponent({
  name: "CountBarsView",
  description: COMPONENT_DESCRIPTIONS.CountBarsView,
  props: ShapeViewSchema,
  component: (renderProps) => <OpenUIShapeView {...renderProps} view="bars" />,
});

export const LeaderboardViewComponent = defineComponent({
  name: "LeaderboardView",
  description: COMPONENT_DESCRIPTIONS.LeaderboardView,
  props: ShapeViewSchema,
  component: (renderProps) => <OpenUIShapeView {...renderProps} view="leaderboard" />,
});

export const EventRatesViewComponent = defineComponent({
  name: "EventRatesView",
  description: COMPONENT_DESCRIPTIONS.EventRatesView,
  props: ShapeViewSchema,
  component: (renderProps) => <OpenUIShapeView {...renderProps} view="events" />,
});

export const FunctionExplorerComponent = defineComponent({
  name: "FunctionExplorer",
  description: COMPONENT_DESCRIPTIONS.FunctionExplorer,
  props: FunctionExplorerSchema,
  component: (renderProps) => <OpenUIFunctionExplorer {...renderProps} />,
});

export const InsightCardComponent = defineComponent({
  name: "InsightCard",
  description: COMPONENT_DESCRIPTIONS.InsightCard,
  props: InsightCardSchema,
  component: (renderProps) => <OpenUIInsightCard {...renderProps} />,
});

export const CompareGroupsComponent = defineComponent({
  name: "CompareGroups",
  description: COMPONENT_DESCRIPTIONS.CompareGroups,
  props: CompareGroupsSchema,
  component: (renderProps) => <OpenUICompareGroups {...renderProps} />,
});

export const CIRulerComponent = defineComponent({
  name: "CIRuler",
  description: COMPONENT_DESCRIPTIONS.CIRuler,
  props: CIRulerSchema,
  component: (renderProps) => <OpenUICIRuler {...renderProps} />,
});

export const ParamsPanelComponent = defineComponent({
  name: "ParamsPanel",
  description: COMPONENT_DESCRIPTIONS.ParamsPanel,
  props: ParamsPanelSchema,
  component: (renderProps) => <OpenUIParamsPanel {...renderProps} />,
});

export const RunCompareCardComponent = defineComponent({
  name: "RunCompareCard",
  description: COMPONENT_DESCRIPTIONS.RunCompareCard,
  props: RunCompareCardSchema,
  component: (renderProps) => <OpenUIRunCompareCard {...renderProps} />,
});

export const SweepCardComponent = defineComponent({
  name: "SweepCard",
  description: COMPONENT_DESCRIPTIONS.SweepCard,
  props: SweepCardSchema,
  component: (renderProps) => <OpenUISweepCard {...renderProps} />,
});

export const DataPreviewCardComponent = defineComponent({
  name: "DataPreviewCard",
  description: COMPONENT_DESCRIPTIONS.DataPreviewCard,
  props: DataPreviewCardSchema,
  component: (renderProps) => <OpenUIDataPreviewCard {...renderProps} />,
});

export const DesignConfirmCardComponent = defineComponent({
  name: "DesignConfirmCard",
  description: COMPONENT_DESCRIPTIONS.DesignConfirmCard,
  props: DesignConfirmCardSchema,
  component: (renderProps) => <OpenUIDesignConfirmCard {...renderProps} />,
});

export const ThinkingMazeComponent = defineComponent({
  name: "ThinkingMaze",
  description: COMPONENT_DESCRIPTIONS.ThinkingMaze,
  props: ThinkingMazeSchema,
  component: ({ props }) => (
    <div className={spanClass(props.span, 12)}>
      {props.step ? (
        <ThinkingMaze step={props.step} status={props.status ?? "active"} label={props.label} message={props.message} />
      ) : (
        <ThinkingMazeLive label={props.label} message={props.message} />
      )}
    </div>
  ),
});

const LeafUnion = z.union([
  InsightCardComponent.ref,
  CompareGroupsComponent.ref,
  CIRulerComponent.ref,
  ParamsPanelComponent.ref,
  RunCompareCardComponent.ref,
  SweepCardComponent.ref,
  DataPreviewCardComponent.ref,
  DesignConfirmCardComponent.ref,
  FunctionExplorerComponent.ref,
  AnswerCardComponent.ref,
  AdvancedCardComponent.ref,
  TimeLineViewComponent.ref,
  HeadToHeadViewComponent.ref,
  CountBarsViewComponent.ref,
  LeaderboardViewComponent.ref,
  EventRatesViewComponent.ref,
  ThinkingMazeComponent.ref,
]);

export const GridComponent = defineComponent({
  name: "Grid",
  description: COMPONENT_DESCRIPTIONS.Grid,
  props: z.object({
    children: z.array(LeafUnion).describe("Cards to arrange on the 12-column grid."),
    columns: z.number().optional().describe("Optional column count (default 12)."),
  }),
  component: ({ props, renderNode }) => (
    <div className="col-span-12 grid grid-cols-12 gap-3">
      {renderNode(props.children)}
    </div>
  ),
});

export const StackComponent = defineComponent({
  name: "Stack",
  description: COMPONENT_DESCRIPTIONS.Stack,
  props: z.object({
    children: z
      .array(
        z.union([
          GridComponent.ref,
          InsightCardComponent.ref,
          CompareGroupsComponent.ref,
          CIRulerComponent.ref,
          ParamsPanelComponent.ref,
          RunCompareCardComponent.ref,
          SweepCardComponent.ref,
          DataPreviewCardComponent.ref,
          DesignConfirmCardComponent.ref,
          FunctionExplorerComponent.ref,
          AnswerCardComponent.ref,
          AdvancedCardComponent.ref,
          TimeLineViewComponent.ref,
          HeadToHeadViewComponent.ref,
          CountBarsViewComponent.ref,
          LeaderboardViewComponent.ref,
          EventRatesViewComponent.ref,
          ThinkingMazeComponent.ref,
        ])
      )
      .describe("Ordered list of cards or Grid rows in the centre canvas."),
    gap: z.enum(["sm", "md", "lg"]).optional(),
  }),
  component: ({ props, renderNode }) => (
    <div className="grid grid-cols-12 gap-3">{renderNode(props.children)}</div>
  ),
});

// Single module-scope library instance
export const statsOpenUILibrary = createLibrary({
  root: "Stack",
  components: [
    StackComponent,
    GridComponent,
    InsightCardComponent,
    CompareGroupsComponent,
    CIRulerComponent,
    ParamsPanelComponent,
    RunCompareCardComponent,
    SweepCardComponent,
    DataPreviewCardComponent,
    DesignConfirmCardComponent,
    FunctionExplorerComponent,
    AnswerCardComponent,
    AdvancedCardComponent,
    TimeLineViewComponent,
    HeadToHeadViewComponent,
    CountBarsViewComponent,
    LeaderboardViewComponent,
    EventRatesViewComponent,
    ThinkingMazeComponent,
  ],
});
