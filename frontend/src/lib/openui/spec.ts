import { createLibrary, defineComponent } from "@openuidev/lang-core";
import { z } from "zod/v4";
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

const noop = () => null;

const InsightCardSpec = defineComponent({
  name: "InsightCard",
  description: COMPONENT_DESCRIPTIONS.InsightCard,
  props: InsightCardSchema,
  component: noop,
});

const CompareGroupsSpec = defineComponent({
  name: "CompareGroups",
  description: COMPONENT_DESCRIPTIONS.CompareGroups,
  props: CompareGroupsSchema,
  component: noop,
});

const CIRulerSpec = defineComponent({
  name: "CIRuler",
  description: COMPONENT_DESCRIPTIONS.CIRuler,
  props: CIRulerSchema,
  component: noop,
});

const ParamsPanelSpec = defineComponent({
  name: "ParamsPanel",
  description: COMPONENT_DESCRIPTIONS.ParamsPanel,
  props: ParamsPanelSchema,
  component: noop,
});

const RunCompareCardSpec = defineComponent({
  name: "RunCompareCard",
  description: COMPONENT_DESCRIPTIONS.RunCompareCard,
  props: RunCompareCardSchema,
  component: noop,
});

const SweepCardSpec = defineComponent({
  name: "SweepCard",
  description: COMPONENT_DESCRIPTIONS.SweepCard,
  props: SweepCardSchema,
  component: noop,
});

const DataPreviewCardSpec = defineComponent({
  name: "DataPreviewCard",
  description: COMPONENT_DESCRIPTIONS.DataPreviewCard,
  props: DataPreviewCardSchema,
  component: noop,
});

const DesignConfirmCardSpec = defineComponent({
  name: "DesignConfirmCard",
  description: COMPONENT_DESCRIPTIONS.DesignConfirmCard,
  props: DesignConfirmCardSchema,
  component: noop,
});

const FunctionExplorerSpec = defineComponent({
  name: "FunctionExplorer",
  description: COMPONENT_DESCRIPTIONS.FunctionExplorer,
  props: FunctionExplorerSchema,
  component: noop,
});

const AnswerCardSpec = defineComponent({
  name: "AnswerCard",
  description: COMPONENT_DESCRIPTIONS.AnswerCard,
  props: AnswerCardSchema,
  component: noop,
});

const AdvancedCardSpec = defineComponent({
  name: "AdvancedCard",
  description: COMPONENT_DESCRIPTIONS.AdvancedCard,
  props: AdvancedCardSchema,
  component: noop,
});

const TimeLineViewSpec = defineComponent({
  name: "TimeLineView",
  description: COMPONENT_DESCRIPTIONS.TimeLineView,
  props: ShapeViewSchema,
  component: noop,
});

const HeadToHeadViewSpec = defineComponent({
  name: "HeadToHeadView",
  description: COMPONENT_DESCRIPTIONS.HeadToHeadView,
  props: ShapeViewSchema,
  component: noop,
});

const CountBarsViewSpec = defineComponent({
  name: "CountBarsView",
  description: COMPONENT_DESCRIPTIONS.CountBarsView,
  props: ShapeViewSchema,
  component: noop,
});

const LeaderboardViewSpec = defineComponent({
  name: "LeaderboardView",
  description: COMPONENT_DESCRIPTIONS.LeaderboardView,
  props: ShapeViewSchema,
  component: noop,
});

const EventRatesViewSpec = defineComponent({
  name: "EventRatesView",
  description: COMPONENT_DESCRIPTIONS.EventRatesView,
  props: ShapeViewSchema,
  component: noop,
});

const ThinkingMazeSpec = defineComponent({
  name: "ThinkingMaze",
  description: COMPONENT_DESCRIPTIONS.ThinkingMaze,
  props: ThinkingMazeSchema,
  component: noop,
});

const LeafUnion = z.union([
  InsightCardSpec.ref,
  CompareGroupsSpec.ref,
  CIRulerSpec.ref,
  ParamsPanelSpec.ref,
  RunCompareCardSpec.ref,
  SweepCardSpec.ref,
  DataPreviewCardSpec.ref,
  DesignConfirmCardSpec.ref,
  FunctionExplorerSpec.ref,
  AnswerCardSpec.ref,
  AdvancedCardSpec.ref,
  TimeLineViewSpec.ref,
  HeadToHeadViewSpec.ref,
  CountBarsViewSpec.ref,
  LeaderboardViewSpec.ref,
  EventRatesViewSpec.ref,
  ThinkingMazeSpec.ref,
]);

const GridSpec = defineComponent({
  name: "Grid",
  description: COMPONENT_DESCRIPTIONS.Grid,
  props: z.object({
    children: z.array(LeafUnion).describe("Cards to arrange on the 12-column grid."),
    columns: z.number().optional().describe("Optional column hint (default 12)."),
  }),
  component: noop,
});

const StackSpec = defineComponent({
  name: "Stack",
  description: COMPONENT_DESCRIPTIONS.Stack,
  props: z.object({
    children: z
      .array(
        z.union([
          GridSpec.ref,
          InsightCardSpec.ref,
          CompareGroupsSpec.ref,
          CIRulerSpec.ref,
          ParamsPanelSpec.ref,
          RunCompareCardSpec.ref,
          SweepCardSpec.ref,
          DataPreviewCardSpec.ref,
          DesignConfirmCardSpec.ref,
          FunctionExplorerSpec.ref,
          AnswerCardSpec.ref,
          AdvancedCardSpec.ref,
          TimeLineViewSpec.ref,
          HeadToHeadViewSpec.ref,
          CountBarsViewSpec.ref,
          LeaderboardViewSpec.ref,
          EventRatesViewSpec.ref,
          ThinkingMazeSpec.ref,
        ])
      )
      .describe("Ordered list of cards or Grid rows in the centre canvas."),
    gap: z.enum(["sm", "md", "lg"]).optional(),
  }),
  component: noop,
});

const serverSpecLibrary = createLibrary({
  root: "Stack",
  components: [
    StackSpec,
    GridSpec,
    InsightCardSpec,
    CompareGroupsSpec,
    CIRulerSpec,
    ParamsPanelSpec,
    RunCompareCardSpec,
    SweepCardSpec,
    DataPreviewCardSpec,
    DesignConfirmCardSpec,
    FunctionExplorerSpec,
    AnswerCardSpec,
    AdvancedCardSpec,
    TimeLineViewSpec,
    HeadToHeadViewSpec,
    CountBarsViewSpec,
    LeaderboardViewSpec,
    EventRatesViewSpec,
    ThinkingMazeSpec,
  ],
});

export function getOpenUILibrarySpec() {
  return serverSpecLibrary.toSpec();
}
