import { createLibrary, defineComponent, createParser, parseMessage, isElementNode } from "@openuidev/lang-core";
import { z } from "zod/v4";

export const descriptions = {
  Verdict: "Current leader and both calculated rates.",
  Weighting: "Interactive sensitivity chart and slider showing how a different segment weighting changes the answer.",
  Records: "Original evidence counts for every segment and pooled total.",
  Exposure:"Compare the mix of attempts across segments for each group, showing why aggregate rates can differ.",
  EvidenceAudit:"Evidence review with selected source, checked alternatives, matching/differing tables, Monid costs and execution trace. Include in live investigations.",
  PriceStress:"Sensitivity to a hypothetical price of the longest subscription term. Shows an exact price breakpoint for current duration; never changes source prices.",
  PlanBudget:"Interactive budget ceiling; shows how many months of access the user can afford at verified prices.",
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
const A=leaf("EvidenceAudit"), PB=leaf("PlanBudget"), PS=leaf("PriceStress");
const instruments=z.union([V.ref,W.ref,R.ref,B.ref,E.ref,P.ref,D.ref,C.ref,F.ref,S.ref,FV.ref,CC.ref,AC.ref,TT.ref,OM.ref,A.ref,PB.ref,PS.ref]);
const Pair=defineComponent({name:"Pair",description:"Place two complementary instruments beside each other on larger screens. Stack on mobile. Use for verdict + primary control, or two evidence views.",props:z.object({children:z.array(instruments).length(2)}),component:()=>null});
const Focus=defineComponent({name:"Focus",description:"A dominant interactive chart or verdict with a narrower column of one or two complementary controls or summaries. On mobile the primary instrument appears first.",props:z.object({primary:instruments, support:z.array(instruments).min(1).max(2)}),component:()=>null});
const Report=defineComponent({name:"Report", description:"Investigation screen. Split places the first two cards in columns on wide screens.",
  props:z.object({children:z.array(z.union([instruments,Pair.ref,Focus.ref])), layout:layoutSchema.optional()}),component:()=>null});
const specLibrary=createLibrary({root:"Report",components:[Report,Pair,Focus,V,W,R,B,E,P,D,C,F,S,FV,CC,AC,TT,OM,A,PB,PS]});
export const reportSpec=specLibrary.toSpec();
export const defaultProgram='root = Report([Verdict(), Weighting(), Records()], "split")';
export const planProgram='root = Report([PlanVerdict(), Duration(), CostCurve(), Schedule(), PlanPrices()], "split")';
export const liveRateProgram='root = Report([Pair([Verdict(), Weighting()]), SeasonBars(), Records(), EvidenceAudit()])';
export const livePlanProgram='root = Report([Focus(CostCurve(), [PlanVerdict(), Duration()]), PriceStress(), Pair([PlanBudget(), Schedule()]), PlanPrices(), EvidenceAudit()])';
export const footballProgram='root = Report([Focus(CutoffCurve(), [FootballVerdict(), AdjustmentControl()]), TierTable(), OpponentMix()])';

type ReportKind = "rates"|"plans"|"football";
const allowedByKind: Record<ReportKind,string[]> = {
  rates:["Verdict","Weighting","Records","Exposure","SeasonBars","EvidenceAudit"],
  plans:["PlanVerdict","Duration","CostCurve","PlanPrices","Schedule","PlanBudget","PriceStress","EvidenceAudit"],
  football:["FootballVerdict","CutoffCurve","AdjustmentControl","TierTable","OpponentMix"],
};
const requiredByKind: Record<ReportKind,string[]> = {
  rates:["Verdict","Weighting"],
  plans:["PlanVerdict","Duration","PlanPrices","Schedule"],
  football:["FootballVerdict","CutoffCurve","AdjustmentControl"],
};

/** Per-report generation schemas prevent the model choosing instruments
 * from unrelated workspaces. The renderer/validator still understands all
 * saved programs; this restriction is only the generation contract. */
export function reportSpecFor(kind: ReportKind, live: boolean) {
  const all = [V,W,R,B,E,P,D,C,F,S,FV,CC,AC,TT,OM,A,PB,PS];
  const leaves = all.filter(c => allowedByKind[kind].includes(c.name) && (live || c.name !== "EvidenceAudit"));
  const refs = leaves.map(c => c.ref);
  const allowed = z.union([refs[0],refs[1],...refs.slice(2)]);
  const allowedFocus = leaves.filter(c=>c.name!=="EvidenceAudit").map(c=>c.ref);
  const focusRefs = z.union([allowedFocus[0],allowedFocus[1],...allowedFocus.slice(2)]);
  const PairFor=defineComponent({name:"Pair",description:"Exactly two different instruments, side by side.",props:z.object({children:z.array(allowed).length(2)}),component:()=>null});
  const FocusFor=defineComponent({name:"Focus",description:"A primary instrument and one or two different supporting instruments.",props:z.object({primary:focusRefs,support:z.array(focusRefs).min(1).max(2)}),component:()=>null});
  const ReportFor=defineComponent({name:"Report",description:"An ordered list of instruments. Omit layout when using Pair or Focus.",props:z.object({children:z.array(z.union([allowed,PairFor.ref,FocusFor.ref])),layout:layoutSchema.optional()}),component:()=>null});
  return createLibrary({root:"Report",components:[ReportFor,PairFor,FocusFor,...leaves]}).toSpec();
}

// Validate leaf identity, required instruments and explicit two-item Pair groups.
// The renderer’s component schemas protect live rendering.
export function validReport(text:string,kind:ReportKind="rates",requireAudit=false) {
  const parsed=createParser(specLibrary.toJSONSchema(),"Report").parse(parseMessage(text).content);
  const children=parsed.root?.props.children;
  if(parsed.root?.typeName!=="Report"||!Array.isArray(children)||parsed.meta.incomplete||parsed.meta.errors.length||parsed.meta.unresolved.length||parsed.queryStatements.length||parsed.mutationStatements.length||Object.keys(parsed.stateDeclarations).length)return false;
  if(parsed.root.props.layout==="split"&&children.some(c=>isElementNode(c)&&["Pair","Focus"].includes(c.typeName)))return false;
  const names=children.flatMap(c=>{
    if(!isElementNode(c))return [null];
    if(c.typeName==="Focus"){
      const support=c.props.support;
      if(!Array.isArray(support)||support.length<1||support.length>2)return [null];
      return [c.props.primary,...support].map(n=>isElementNode(n)&&n.typeName!=="EvidenceAudit"?n.typeName:null);
    }
    if(c.typeName!=="Pair")return [c.typeName];
    const nested=c.props.children;
    if(!Array.isArray(nested)||nested.length!==2)return [null];
    return nested.map(n=>isElementNode(n)?n.typeName:null);
  });
  const allowed=allowedByKind[kind], required=requiredByKind[kind];
  return names.every(n=>n!==null&&allowed.includes(n))&&new Set(names).size===names.length&&required.every(n=>names.includes(n))&&(!requireAudit||names.includes("EvidenceAudit"));
}
