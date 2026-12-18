import {createLibrary,defineComponent,createParser,parseMessage,isElementNode} from "@openuidev/lang-core";
import {z} from "zod/v4";
export const entityDescriptions={
 PickEntities:"Choose two named source records.",
 AttributeFocus:"Inspect one source attribute and same-currency billing equivalents when supported.",
 ComparisonMatrix:"Compare source attributes without inference.",
} as const;
const leaf=(name:keyof typeof entityDescriptions)=>defineComponent({name,description:entityDescriptions[name],props:z.object({}),component:()=>null});
const Pick=leaf("PickEntities"),Focus=leaf("AttributeFocus"),Matrix=leaf("ComparisonMatrix");
const Report=defineComponent({name:"EntityReport",description:"Compose a descriptive entity comparison using all three instruments.",props:z.object({children:z.array(z.union([Pick.ref,Focus.ref,Matrix.ref]))}),component:()=>null});
const library=createLibrary({root:"EntityReport",components:[Report,Pick,Focus,Matrix]});
export const entitySpec=library.toSpec();
export const entityFallback='root = EntityReport([PickEntities(), AttributeFocus(), ComparisonMatrix()])';
export function validEntityReport(text:string){
  const p=createParser(library.toJSONSchema(),"EntityReport").parse(parseMessage(text).content);
  const children=p.root?.props.children;
  if(p.root?.typeName!=="EntityReport"||!Array.isArray(children)||p.meta.incomplete||p.meta.errors.length||p.meta.unresolved.length||p.queryStatements.length||p.mutationStatements.length||Object.keys(p.stateDeclarations).length)return false;
  const names=children.map(c=>isElementNode(c)?c.typeName:null);
  return names.length===3&&Object.keys(entityDescriptions).every(n=>names.includes(n));
}
