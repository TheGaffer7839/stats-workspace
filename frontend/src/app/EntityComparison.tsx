"use client";

import {createContext,useContext,useState,useEffect} from "react";
import {createLibrary,defineComponent,Renderer} from "@openuidev/react-lang";
import {z} from "zod/v4";
import {parseMessage} from "@openuidev/lang-core";
import {entityDescriptions,entityFallback,validEntityReport} from "./entity-spec";
import LayoutDetails from "./LayoutDetails";
import {ArrowDownUp} from "lucide-react";
import styles from "./entity.module.css";

export type EntityData={
  entity_header:string;
  fields:string[];
  options:{label:string;values:{raw:string;billing:null|{currency:string;monthly:string;months:number;minor_numerator:number;minor_denominator:number}}[]}[];
  selected:[number,number];
};
type State={data:EntityData;pair:[number,number];setPair:(p:[number,number])=>void;metric:number;setMetric:(m:number)=>void};
const Context=createContext<State|null>(null);
function useComparison(){const ctx=useContext(Context);if(!ctx)throw Error("Missing comparison");return ctx;}
function PickView(){
 const {data,pair,setPair}=useComparison();
 return <section className={styles.panel}><div className={styles.top}><h2>Who are you comparing?</h2><button onClick={()=>setPair([pair[1],pair[0]])}><ArrowDownUp size={15}/> Swap</button></div>
 <div className={styles.selects}>{pair.map((index,i)=><label key={i}>{i===0?"First":"Second"} {data.entity_header.toLowerCase()}<select value={index} onChange={e=>setPair(i===0?[+e.target.value,pair[1]]:[pair[0],+e.target.value])}>{data.options.map((o,j)=><option key={j} value={j} disabled={j===pair[1-i]}>{o.label}</option>)}</select></label>)}</div></section>
}
const display=(v:EntityData["options"][number]["values"][number])=>v.raw.trim()||"Not verified";
function FocusView(){
 const {data,pair,metric,setMetric}=useComparison();
 const [a,b]=pair.map(i=>data.options[i]),values=[a.values[metric],b.values[metric]];
 const billing=values.every(v=>v.billing)&&values[0].billing?.currency===values[1].billing?.currency;
 const left=values[0].billing,right=values[1].billing;
 const lead=billing&&left&&right?Math.sign(left.minor_numerator*right.minor_denominator-right.minor_numerator*left.minor_denominator):null;
 return <section className={styles.panel}><div className={styles.top}><h2>Compare what matters</h2><label className={styles.metric}>Attribute<select value={metric} onChange={e=>setMetric(+e.target.value)}>{data.fields.map((f,i)=><option key={i} value={i}>{f}</option>)}</select></label></div>
 <div className={styles.focus}>{[a,b].map((o,i)=><article key={o.label}><p>{o.label}</p><strong>{display(values[i])}</strong>{billing&&values[i].billing&&<small>{values[i].billing!.currency} {values[i].billing!.monthly} / month equivalent · {values[i].billing!.months} month billing</small>}</article>)}</div>
 {lead!==null?<p className={styles.verdict}>{lead===0?"Same effective monthly price.":`${lead<0?a.label:b.label} has the lower effective monthly price.`} Actual upfront payment may differ. Plan benefits and market are not independently verified.</p>:<p className={styles.note}>Compare the source values directly. There is no overall winner without deciding which attributes matter to you.</p>}
 </section>
}
function MatrixView(){
 const {data,pair,metric,setMetric}=useComparison();
 const [a,b]=pair.map(i=>data.options[i]);
 return <section className={styles.panel}><h2>Side-by-side attributes</h2><p className={styles.note}>Select an attribute to inspect it above. These are individual source records, not a statistical sample.</p><div className={styles.tableWrap}><table><thead><tr><th>Attribute</th><th>{a.label}</th><th>{b.label}</th></tr></thead><tbody>{data.fields.map((f,i)=><tr key={i} data-active={metric===i}><th><button aria-pressed={metric===i} onClick={()=>setMetric(i)}>{f}</button></th><td>{display(a.values[i])}</td><td>{display(b.values[i])}</td></tr>)}</tbody></table></div></section>
}
const Pick=defineComponent({name:"PickEntities",description:entityDescriptions.PickEntities,props:z.object({}),component:PickView});
const Focus=defineComponent({name:"AttributeFocus",description:entityDescriptions.AttributeFocus,props:z.object({}),component:FocusView});
const Matrix=defineComponent({name:"ComparisonMatrix",description:entityDescriptions.ComparisonMatrix,props:z.object({}),component:MatrixView});
const Report=defineComponent({name:"EntityReport",description:"Compose a descriptive entity comparison using all three instruments.",props:z.object({children:z.array(z.union([Pick.ref,Focus.ref,Matrix.ref]))}),component:({props,renderNode})=><div className={styles.report}>{renderNode(props.children)}</div>});
const library=createLibrary({root:"EntityReport",components:[Report,Pick,Focus,Matrix]});
export default function EntityComparison({data,question}:{data:EntityData;question?:string|null}){
 const [pair,setPair]=useState(data.selected);
 const [metric,setMetric]=useState(()=>{const i=data.fields.findIndex((_,j)=>data.selected.every(k=>data.options[k].values[j].billing));return i<0?0:i});
 const [program,setProgram]=useState(entityFallback),[status,setStatus]=useState("Default OpenUI layout"),[streaming,setStreaming]=useState(false);
 useEffect(()=>{
   if(!question)return;
   const controller=new AbortController();let active=true;
   async function compose(){
     setStreaming(true);
     try{
       const result=await fetch("/api/investigation",{method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,body:JSON.stringify({kind:"entity",claim:question!.slice(0,400)})});
       if(!result.ok||!result.body)throw Error("Layout unavailable");
       const reader=result.body.getReader(),decoder=new TextDecoder();let text="";
       while(true){const chunk=await reader.read();text+=decoder.decode(chunk.value,{stream:!chunk.done});if(text.length>4000){await reader.cancel();throw Error("Layout too long")}if(chunk.done)break;}
       if(!validEntityReport(text))throw Error("Invalid layout");
       if(active){setProgram(parseMessage(text).content);setStatus("AI-generated OpenUI layout");}
     }catch{if(active){setProgram(entityFallback);setStatus("Default OpenUI layout");}}
     finally{if(active)setStreaming(false);}
   }
   void compose();return ()=>{active=false;controller.abort()};
 },[question]);
 return <Context.Provider value={{data,pair,setPair,metric,setMetric}}><LayoutDetails program={program} status={status} streaming={streaming}/><Renderer library={library} response={program} isStreaming={false}/></Context.Provider>
}
