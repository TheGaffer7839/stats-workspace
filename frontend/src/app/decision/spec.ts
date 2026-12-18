import { createLibrary, defineComponent, createParser, parseMessage, isElementNode } from "@openuidev/lang-core";
import { z } from "zod/v4";
export const descriptions={
  Outcome:"Current decision, cost difference and first winning month from exact user-selected inputs.",
  Assumptions:"Editable usage, holding period and costs; controls update all views.",
  CostLines:"Interactive cost-over-time crossover chart comparing ownership and recurring purchase.",
  ScenarioMap:"Interactive two-dimensional map of usage frequency versus ownership duration. Shows buying/pay-per-use winners and exact cost differences for each scenario; select a cell to update all instruments.",
  Limits:"Minimum monthly usage required to recover the purchase by the chosen date.",
  Sources:"Selected literal offer evidence, source context, user assumptions and actual Monid tool receipts."
};
const leaf=(name:keyof typeof descriptions)=>defineComponent({name,description:descriptions[name],props:z.object({}),component:()=>null});
const O=leaf("Outcome"), A=leaf("Assumptions"), C=leaf("CostLines"), L=leaf("Limits"), S=leaf("Sources"), M=leaf("ScenarioMap");
const items=z.union([O.ref,A.ref,C.ref,L.ref,S.ref,M.ref]);
const Pair=defineComponent({name:"Pair",description:"Two instruments next to one another",props:z.object({children:z.array(items).length(2)}),component:()=>null});
const Decision=defineComponent({name:"Decision",description:"A decision workspace, with appropriate instruments arranged for the question",props:z.object({children:z.array(z.union([items,Pair.ref]))}),component:()=>null});
const library=createLibrary({root:"Decision",components:[Decision,Pair,O,A,C,L,S,M]});
export const decisionSpec=library.toSpec();
export const decisionFallback="root = Decision([Pair([Outcome(), Assumptions()]), CostLines(), ScenarioMap(), Limits(), Sources()])";
export function validDecision(program:string){
 const parsed=createParser(library.toJSONSchema(),"Decision").parse(parseMessage(program).content);
 const children=parsed.root?.props.children;
 if(parsed.root?.typeName!=="Decision"||!Array.isArray(children)||parsed.meta.incomplete||parsed.meta.errors.length||parsed.meta.unresolved.length||parsed.queryStatements.length||parsed.mutationStatements.length||Object.keys(parsed.stateDeclarations).length)return false;
 const names=children.flatMap(c=>!isElementNode(c)?[null]:c.typeName==="Pair"?(Array.isArray(c.props.children)&&c.props.children.length===2?c.props.children.map(n=>isElementNode(n)?n.typeName:null):[null]):[c.typeName]);
 return names.every(n=>n!==null&&Object.keys(descriptions).includes(n))&&new Set(names).size===names.length&&["Outcome","Assumptions","CostLines","Sources"].every(n=>names.includes(n));
}
