import {createLibrary, defineComponent, createParser, parseMessage, isElementNode} from "@openuidev/lang-core";
import {z} from "zod/v4";

export const descriptions = {
  Headline: "The verified answer (or clarification), always first.",
  Visualization: "Interactive chart derived from the answer data.",
  Observations: "Visual cards of each source finding (big figure, side badge, source chip), or calculation steps.",
  Evidence: "Source links, quotes and Monid execution receipts where present.",
  Limitations: "Scope and uncertainty notes supplied by the answer engine.",
} as const;
export type Instrument = keyof typeof descriptions;
export type AnswerShape = {chart: boolean; table: boolean; evidence: boolean; caveats: boolean};
const leaf = (name: Instrument) => defineComponent({name, description: descriptions[name], props: z.object({}), component: () => null});
const Headline = leaf("Headline"), Visualization = leaf("Visualization"), Observations = leaf("Observations"), Evidence = leaf("Evidence"), Limitations = leaf("Limitations");
const Report = defineComponent({name: "AnswerReport", description: "Arrange the available instruments without writing any data.", props: z.object({children: z.array(z.union([Headline.ref, Visualization.ref, Observations.ref, Evidence.ref, Limitations.ref]))}), component: () => null});
const library = createLibrary({root: "AnswerReport", components: [Report, Headline, Visualization, Observations, Evidence, Limitations]});
export const answerSpec = library.toSpec();
export function instruments(shape: AnswerShape): Instrument[] {
  return ["Headline", ...(shape.chart ? ["Visualization" as const] : []),
    ...(shape.table ? ["Observations" as const] : []), ...(shape.evidence ? ["Evidence" as const] : []),
    ...(shape.caveats ? ["Limitations" as const] : [])];
}
export function answerFallback(shape: AnswerShape) {
  return `root = AnswerReport([${instruments(shape).map(n => n + "()").join(", ")}])`;
}
export function validAnswerReport(text: string, shape: AnswerShape) {
  try {
    const p = createParser(library.toJSONSchema(), "AnswerReport").parse(parseMessage(text).content);
    const children = p.root?.props.children;
    if (p.root?.typeName !== "AnswerReport" || !Array.isArray(children) || p.meta.incomplete ||
      p.meta.errors.length || p.meta.unresolved.length || p.queryStatements.length ||
      p.mutationStatements.length || Object.keys(p.stateDeclarations).length) return false;
    const names = children.map(c => isElementNode(c) ? c.typeName : null);
    const required = instruments(shape);
    return names[0] === "Headline" && names.length === required.length && required.every(n => names.includes(n));
  } catch {return false;}
}
