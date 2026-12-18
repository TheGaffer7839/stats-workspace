import { createLibrary, defineComponent, createParser, parseMessage, isElementNode } from "@openuidev/lang-core";
import { z } from "zod/v4";

export const sourceDescriptions = {
  Answer: "Observed result at the currently selected cutoff, with evidence counts and rates if an outcome exists.",
  Cutoff: "Interactive control and sensitivity chart across all sampled thresholds.",
  Groups: "Breakdown of observations by the existing category column at the selected cutoff.",
} as const;
export const sourceLayouts = z.enum(["stack", "answer-first", "chart-first"]);
const leaf = (name: keyof typeof sourceDescriptions) => defineComponent({
  name, description: sourceDescriptions[name], props: z.object({}), component: () => null,
});
const Answer = leaf("Answer"), Cutoff = leaf("Cutoff"), Groups = leaf("Groups");
const SourceReport = defineComponent({
  name: "SourceReport", description: "Compose a source workbench. Choose a layout and order of independent instruments.",
  props: z.object({children: z.array(z.union([Answer.ref, Cutoff.ref, Groups.ref])), layout: sourceLayouts}), component: () => null,
});
const library = createLibrary({root: "SourceReport", components: [SourceReport, Answer, Cutoff, Groups]});
export const sourceSpec = library.toSpec();

export function sourceFallback(hasOutcome: boolean, hasGroup: boolean) {
  return hasOutcome
    ? `root = SourceReport([Answer(), Cutoff()${hasGroup ? ", Groups()" : ""}], "answer-first")`
    : `root = SourceReport([Cutoff(), Answer()${hasGroup ? ", Groups()" : ""}], "chart-first")`;
}
export function validSourceReport(text: string, hasGroup: boolean) {
  const p = createParser(library.toJSONSchema(), "SourceReport").parse(parseMessage(text).content);
  const children = p.root?.props.children;
  if (p.root?.typeName !== "SourceReport" || !Array.isArray(children) || p.meta.incomplete ||
      p.meta.errors.length || p.meta.unresolved.length || p.queryStatements.length ||
      p.mutationStatements.length || Object.keys(p.stateDeclarations).length ||
      !sourceLayouts.safeParse(p.root.props.layout).success) return false;
  const names = children.map(c => isElementNode(c) ? c.typeName : null);
  const required = hasGroup ? ["Answer", "Cutoff", "Groups"] : ["Answer", "Cutoff"];
  return names.length === required.length && required.every(n => names.includes(n));
}
