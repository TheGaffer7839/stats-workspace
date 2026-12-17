import { createLibrary, defineComponent } from "@openuidev/lang-core";
import { z } from "zod/v4";
import {
  CIRulerSchema,
  COMPONENT_DESCRIPTIONS,
  CompareGroupsSchema,
  DataPreviewCardSchema,
  DesignConfirmCardSchema,
  InsightCardSchema,
  ParamsPanelSchema,
  RunCompareCardSchema,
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

const LeafUnion = z.union([
  InsightCardSpec.ref,
  CompareGroupsSpec.ref,
  CIRulerSpec.ref,
  ParamsPanelSpec.ref,
  RunCompareCardSpec.ref,
  DataPreviewCardSpec.ref,
  DesignConfirmCardSpec.ref,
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
          DataPreviewCardSpec.ref,
          DesignConfirmCardSpec.ref,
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
    DataPreviewCardSpec,
    DesignConfirmCardSpec,
  ],
});

export function getOpenUILibrarySpec() {
  return serverSpecLibrary.toSpec();
}
