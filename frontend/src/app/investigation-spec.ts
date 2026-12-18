import { createLibrary, defineComponent, createParser, parseMessage, isElementNode } from "@openuidev/lang-core";
import { z } from "zod/v4";

export const descriptions = {
  Verdict: "Current leader and both calculated rates.",
  Weighting: "Interactive sensitivity chart and slider showing how a different segment weighting changes the answer.",
  Records: "Original evidence counts for every segment and pooled total.",
  Exposure:"Compare the mix of attempts across segments for each group, showing why aggregate rates can differ.",
  PlanVerdict:"Lowest total subscription cost and savings, calculated for the chosen access duration.",
  Duration:"Interactive months-of-access slider and quick duration buttons.",
  CostCurve:"Interactive cost versus duration chart comparing the cheapest purchase schedule and monthly-only purchases.",
  PlanPrices:"Official source prices per term and total costs if buying only that term.",
  Schedule:"Exact purchase combination for cheapest coverage, including unused time and assumptions.",
  SeasonBars: "Side-by-side bars comparing both groups within each segment, useful for identifying reversals across groups.",
  FootballVerdict:"Current football answer: whether teams at or above the possession cutoff win more often, with blended win rates and gap.",
  CutoffCurve:"Interactive completed-pass-share cutoff slider and chart of raw and opponent-tier-adjusted win-rate gaps across cutoffs.",
  AdjustmentControl:"Interactive sensitivity slider and chart that moves from matches as played to equal weighting of Top 6, Middle 8 and Bottom 6 opponent tiers.",
  TierTable:"Win rates above and below the cutoff within each opponent tier, with counts, gaps, equal-tier average and raw totals.",
  OpponentMix:"Opponent-tier composition of the above-cutoff and below-cutoff groups, explaining how opponent strength mixes with possession.",
};
export const layoutSchema = z.enum(["stack","split"]);
const leaf = (name:keyof typeof descriptions) => defineComponent({
  name, description:descriptions[name], props:z.object({}), component:()=>null
});
const V=leaf("Verdict"), W=leaf("Weighting"), R=leaf("Records"), B=leaf("SeasonBars"), E=leaf("Exposure");
const P=leaf("PlanVerdict"),D=leaf("Duration"),C=leaf("CostCurve"),F=leaf("PlanPrices"),S=leaf("Schedule");
const FV=leaf("FootballVerdict"), CC=leaf("CutoffCurve"), AC=leaf("AdjustmentControl"), TT=leaf("TierTable"), OM=leaf("OpponentMix");
const Report=defineComponent({name:"Report", description:"Investigation screen. Split places the first two cards in columns on wide screens.",
  props:z.object({children:z.array(z.union([V.ref,W.ref,R.ref,B.ref,E.ref,P.ref,D.ref,C.ref,F.ref,S.ref,FV.ref,CC.ref,AC.ref,TT.ref,OM.ref])), layout:layoutSchema.optional()}),component:()=>null});
const specLibrary=createLibrary({root:"Report",components:[Report,V,W,R,B,E,P,D,C,F,S,FV,CC,AC,TT,OM]});
export const reportSpec=specLibrary.toSpec();
export const defaultProgram='root = Report([Verdict(), Weighting(), Records()], "split")';
export const planProgram='root = Report([PlanVerdict(), Duration(), CostCurve(), Schedule(), PlanPrices()], "split")';
export const footballProgram='root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), TierTable(), OpponentMix()], "split")';

type ReportKind = "rates"|"plans"|"football";
const allowedByKind: Record<ReportKind,string[]> = {
  rates:["Verdict","Weighting","Records","Exposure","SeasonBars"],
  plans:["PlanVerdict","Duration","CostCurve","PlanPrices","Schedule"],
  football:["FootballVerdict","CutoffCurve","AdjustmentControl","TierTable","OpponentMix"],
};
const requiredByKind: Record<ReportKind,string[]> = {
  rates:["Verdict","Weighting"],
  plans:["PlanVerdict","Duration","PlanPrices","Schedule"],
  football:["FootballVerdict","CutoffCurve","AdjustmentControl"],
};

// Only our argument-free instruments and the two built-in layouts are
// accepted at completion. The renderer's component schemas protect live rendering.
export function validReport(text:string,kind:ReportKind="rates") {
  const parsed=createParser(specLibrary.toJSONSchema(),"Report").parse(parseMessage(text).content);
  const children=parsed.root?.props.children;
  if(parsed.root?.typeName!=="Report"||!Array.isArray(children)||parsed.meta.incomplete||parsed.meta.errors.length||parsed.meta.unresolved.length||parsed.queryStatements.length||parsed.mutationStatements.length||Object.keys(parsed.stateDeclarations).length)return false;
  const names=children.map(c=>isElementNode(c)?c.typeName:null);
  const allowed=allowedByKind[kind], required=requiredByKind[kind];
  return names.every(n=>n!==null&&allowed.includes(n))&&new Set(names).size===names.length&&required.every(n=>names.includes(n));
}
