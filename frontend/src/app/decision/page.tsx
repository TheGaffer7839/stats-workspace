"use client";
import { useEffect,useState } from "react";
import Brand from "../Brand";
import LayoutDetails from "../LayoutDetails";
import Trace,{type TraceStep} from "../Trace";
import { createLibrary,defineComponent,Renderer } from "@openuidev/react-lang";
import { parseMessage } from "@openuidev/lang-core";
import { z } from "zod/v4";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {classifyQuestion,subscriptionQuestion} from "../entry-routing";
import {rankProductSources,relevantPrice} from "../source-discovery";
import { ArrowLeft,ArrowRight,ExternalLink,Search,ScanLine,LoaderCircle,Check,Bookmark,RotateCcw,Wallet,ShoppingBag } from "lucide-react";
import { DecisionContext,OutcomeView,AssumptionsView,CostLinesView,ScenarioMapView,LimitsView,SourcesView } from "./DecisionInstruments";
import { descriptions,decisionFallback,validDecision } from "./spec";
import { type Inputs,type Quote,type Market,calculate,compatible,currencies,currencyText } from "./math";
import { ReceiptTrail,type Receipt } from "../EvidenceInstruments";
import type { Source } from "../source-discovery";
import styles from "./decision.module.css";

const Outcome=defineComponent({name:"Outcome",description:descriptions.Outcome,props:z.object({}),component:OutcomeView});
const Assumptions=defineComponent({name:"Assumptions",description:descriptions.Assumptions,props:z.object({}),component:AssumptionsView});
const CostLines=defineComponent({name:"CostLines",description:descriptions.CostLines,props:z.object({}),component:CostLinesView});
const ScenarioMap=defineComponent({name:"ScenarioMap",description:descriptions.ScenarioMap,props:z.object({}),component:ScenarioMapView});
const Limits=defineComponent({name:"Limits",description:descriptions.Limits,props:z.object({}),component:LimitsView});
const Sources=defineComponent({name:"Sources",description:descriptions.Sources,props:z.object({}),component:SourcesView});
const items=z.union([Outcome.ref,Assumptions.ref,CostLines.ref,Limits.ref,Sources.ref,ScenarioMap.ref]);
const Pair=defineComponent({name:"Pair",description:"Two instruments",props:z.object({children:z.array(items).length(2)}),component:({props,renderNode})=><div className={styles.pair}>{renderNode(props.children)}</div>});
const Decision=defineComponent({name:"Decision",description:"Decision workspace",props:z.object({children:z.array(z.union([items,Pair.ref]))}),component:({props,renderNode})=><>{renderNode(props.children)}</>});
const library=createLibrary({root:"Decision",components:[Decision,Pair,Outcome,Assumptions,CostLines,Limits,Sources,ScenarioMap]});
const labels={us:"United States",in:"India",gb:"United Kingdom"};
type ToolQuote={quote:{provider:string;endpoint:string;price:{amount:{value:number;currency:string}}};enabled:boolean};
type Saved={query:string;market:Market;selected:Quote;inputs:Inputs;receipts:Receipt[];program:string};
async function post(path:string,body:unknown){
 const r=await fetch("/api/backend/evidence/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(125000)});
 const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request failed");return d;
}
function defaultInputs(market:Market,upfront:number):Inputs{
 return {upfront,outside:market==="in"?15000:market==="gb"?350:400,own:market==="in"?2500:75,maintenance:0,uses:20,months:6};
}
export default function DecisionPage(){
 const router=useRouter();
 const [query,setQuery]=useState("Bialetti Moka Express 3 cup stovetop coffee maker");
 const [market,setMarket]=useState<Market>("us");
 const [sources,setSources]=useState<Source[]>([]);
 const [quotes,setQuotes]=useState<Quote[]>([]);
 const [receipts,setReceipts]=useState<Receipt[]>([]);
 const [selected,setSelected]=useState<Quote|null>(null);
 const [inputs,setInputs]=useState<Inputs>(defaultInputs("us",0));
 const [program,setProgram]=useState(decisionFallback);
 const [busy,setBusy]=useState(false);
 const [streaming,setStreaming]=useState(false);
 const [status,setStatus]=useState("");
 const [phase,setPhase]=useState<"search"|"inspect"|"compose"|"tool"|null>(null);
 const [tool,setTool]=useState<ToolQuote|null>(null);
 const [sourceUrl,setSourceUrl]=useState("");
 const [manualPrice,setManualPrice]=useState("");
 useEffect(()=>{
   const product=new URLSearchParams(window.location.search).get("product")?.trim().slice(0,200);
   if(product)queueMicrotask(()=>setQuery(product));
 },[]);
 const currency=currencies[market];
 const refresh=()=>{setSelected(null);setQuotes([]);setSources([]);setReceipts([]);setTool(null);setStatus("")};
 const change=(v:Partial<Inputs>)=>{setInputs(x=>({...x,...v}));setStatus(s=>s.startsWith("Saved")?"Unsaved changes · save to keep this version":s)};
 function addQuotes(incoming:Quote[]){
   setQuotes(old=>{
     const all=[...incoming.filter(q=>compatible(q,market)&&relevantPrice(query,q)),...old].sort((a,b)=>Number(b.provenance==="shopping")-Number(a.provenance==="shopping"));
     return all.filter((q,i)=>all.findIndex(x=>x.url===q.url&&x.cents===q.cents&&x.title===q.title&&x.provenance===q.provenance)===i).slice(0,36);
   });
 }
 async function inspect(urls:string[]){
   setPhase("inspect");setStatus("Reading source pages for literal price mentions…");
   const result=await post("prices",{urls});
   setReceipts(old=>[...old,result.receipt]);addQuotes(result.quotes??[]);
   setStatus(result.quotes?.some((q:Quote)=>compatible(q,market)&&relevantPrice(query,q))?"Review the matching price mentions. Choose the correct variant and currency.":"No matching product price found. Try another seller or enter a price yourself.");
 }
 async function search(){
   if(classifyQuestion(query)==="plans"){router.push("/investigate?q="+encodeURIComponent(subscriptionQuestion(query,market)));return;}
   setBusy(true);refresh();setPhase("search");setStatus("Discovering live product sources through Monid…");
   try{
     const result=await post("search",{claim:query.trim()+" price "+labels[market],purpose:"prices"});
     const ranked=rankProductSources(query,result.sources??[]);
     setSources(ranked);setReceipts([result.receipt]);
     const urls=ranked.slice(0,3).map((s:Source)=>s.url);
     if(urls.length)await inspect(urls);else setStatus("No source pages found. Try another search.");
   }catch(e){setStatus(e instanceof Error?e.message:"Search failed")}
   finally{setBusy(false);setPhase(null)}
 }
 async function fetchSource(url:string){
   setBusy(true);try{await inspect([url]);}catch(e){setStatus(e instanceof Error?e.message:"Fetch failed")}finally{setBusy(false);setPhase(null)}
 }
 async function previewShopping(){
   setBusy(true);setPhase("tool");setStatus("Inspecting a structured shopping tool and its current cost…");
   try{const result=await post("shopping",{query, country:market,confirm:false});setTool(result);setStatus(result.enabled?"Provider inspected. Explicitly confirm the one-use paid call below.":"Provider inspected. Paid calls are disarmed by the workspace operator; free search remains available.")}
   catch(e){setStatus(e instanceof Error?e.message:"Tool unavailable")}finally{setBusy(false);setPhase(null)}
 }
 async function shopping(){
   if(!tool?.enabled)return;
   setBusy(true);setTool(null);setPhase("tool");setStatus("Executing authorized structured shopping lookup…");
   try{const result=await post("shopping",{query,country:market,confirm:true});setReceipts(old=>[...old,result.receipt]);addQuotes(result.quotes??[]);setStatus(result.quotes?.length?"Structured shopping offers received. Confirm the exact product and price.":"No compatible shopping results returned.")}
   catch(e){setStatus(e instanceof Error?e.message:"Shopping failed")}finally{setBusy(false);setPhase(null)}
 }
 async function choose(quote:Quote){
   if(!compatible(quote,market))return;
   setSelected(quote);setInputs(defaultInputs(market,quote.cents));setProgram(decisionFallback);setBusy(true);setStreaming(true);setPhase("compose");setStatus("Composing your OpenUI decision…");
   try{
     const response=await fetch("/api/investigation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({kind:"ownership",claim:("When does buying "+query+" become cheaper than paying per use?").slice(0,400),live:quote.provenance!=="manual",metric:"Ownership cost",sources:receipts.length}),signal:AbortSignal.timeout(40000)});
     if(!response.ok||!response.body)throw Error("Gateway unavailable");
     const reader=response.body.getReader(),decoder=new TextDecoder();let generated="";
     while(true){
       const {done,value}=await reader.read();generated+=decoder.decode(value,{stream:!done});
       if(generated.length>4000){await reader.cancel();throw Error("Invalid layout")}
       const content=parseMessage(generated,{streaming:!done}).content;
       if(validDecision(content))setProgram(content);
       if(done)break;
     }
     if(!validDecision(generated))throw Error("Invalid generated layout");
     setProgram(parseMessage(generated).content);setStatus("AI-generated OpenUI decision");
   }catch{setProgram(decisionFallback);setStatus("Validated default OpenUI decision · generation unavailable")}
   finally{setBusy(false);setStreaming(false);setPhase(null)}
 }
 function save(){
   if(!selected)return;
   try{const payload:Saved={query,market,selected,inputs,receipts,program};localStorage.setItem("breakpoint:ownership:v1",JSON.stringify(payload));setStatus("Saved on this device")}catch{setStatus("Browser storage unavailable")}
 }
 function restore(){
   try{const s=JSON.parse(localStorage.getItem("breakpoint:ownership:v1")||"null") as Saved|null;if(!s||!validDecision(s.program)||!compatible(s.selected,s.market))throw Error();calculate(s.inputs);setQuery(s.query);setMarket(s.market);setSelected(s.selected);setInputs(s.inputs);setReceipts(s.receipts);setProgram(s.program);setQuotes([s.selected]);setSources([]);setTool(null);setStatus("Saved decision reopened · no new calls")}
   catch{setStatus("No compatible saved decision found")}
 }
 const trace:TraceStep[]=[
   {label:"Find sources",state:phase==="search"?"active":sources.length?"done":phase==="inspect"||phase==="compose"?"skipped":"pending",description:sources.length?sources.length+" sources":undefined},
   {label:"Check prices",state:phase==="inspect"?"active":quotes.length||selected?.provenance==="page"?"done":selected?.provenance==="manual"?"skipped":"pending"},
   {label:"Choose price",state:selected?"done":quotes.length?"review":"pending"},
   {label:"Build decision",state:phase==="compose"?"active":"pending"}
 ];
 return <main className={styles.page}>
  <a className="bp-skip" href="#decision-content">Skip to decision</a>
  <header className={styles.top}><Brand/><nav><Link href="/"><ArrowLeft size={15}/> New question</Link><Link href="/investigate">Investigations</Link><Link href="/lab">Analysis lab <ExternalLink size={13}/></Link></nav></header>
  <div className={styles.shell}>
   <aside className={styles.side}><span className={styles.kicker}>Decision workspace</span><h1>Buy it once.<br/> Or keep paying?</h1><p>Find a price or enter your own quote, then see exactly how much you would need to use it.</p>
    <form onSubmit={e=>{e.preventDefault();void search()}}>
     <label htmlFor="product">What are you considering?</label>
     <textarea id="product" onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} name="product" autoComplete="off" rows={3} maxLength={200} required value={query} disabled={busy} onChange={e=>{setQuery(e.target.value);refresh()}}/>
     <label htmlFor="market">Market</label><select id="market" name="market" value={market} disabled={busy} onChange={e=>{setMarket(e.target.value as Market);refresh()}}>{Object.entries(labels).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select>
     {classifyQuestion(query)==="plans"&&<p className={styles.routeHint}>This looks like a subscription. We’ll compare billing periods instead of treating it as a purchase.</p>}
     <button className={styles.primary} disabled={busy||query.trim().length<3}>{busy?<LoaderCircle size={16}/>:<Search size={16}/>} {classifyQuestion(query)==="plans"?"Compare subscription plans":"Find live prices"}</button>
    </form>
    <details><summary>Use a product page directly</summary><form onSubmit={e=>{e.preventDefault();void fetchSource(sourceUrl)}}><input type="url" name="source-url" autoComplete="off" value={sourceUrl} required placeholder="https://…" aria-label="Product URL" onChange={e=>setSourceUrl(e.target.value)}/><button disabled={busy}>Read page <ArrowRight size={14}/></button></form></details>
    <details><summary>Enter a price yourself</summary><form onSubmit={e=>{e.preventDefault();const cents=Math.round(Number(manualPrice)*100);if(Number.isSafeInteger(cents)&&cents>0&&cents<=100000000)void choose({token:manualPrice,cents,currency,context:"Upfront price entered by you. Not verified by Monid.",provenance:"manual",title:query})}}><label htmlFor="manual">Upfront price ({currency})</label><input id="manual" name="manual-price" inputMode="decimal" autoComplete="off" type="number" min=".01" max="1000000" step=".01" required value={manualPrice} onChange={e=>setManualPrice(e.target.value)}/><button disabled={busy||query.trim().length<3}>Explore this price <ArrowRight size={14}/></button></form></details>
    <button className={styles.secondary} onClick={previewShopping} disabled={busy||query.trim().length<3}><ShoppingBag size={15}/> Inspect structured shopping tool</button>
    {tool&&<div className={styles.tool}><strong>{tool.quote.provider} {tool.quote.endpoint}</strong><p>Inspected price: USD {tool.quote.price.amount.value.toLocaleString("en-US",{maximumFractionDigits:6})} per call.</p><button disabled={busy||!tool.enabled} onClick={shopping}>{tool.enabled?"Confirm one paid lookup":"Paid lookup disarmed"}</button></div>}
    <button className={styles.secondary} disabled={busy} onClick={restore}><RotateCcw size={15}/> Reopen saved decision</button>
    <div className={styles.sideFoot}><Wallet size={18}/><strong>Evidence before advice</strong><p>Free discovery and page retrieval are the default. Structured paid shopping is only enabled for a single explicitly authorized call.</p></div>
   </aside>
   <div className={styles.main} id="decision-content" tabIndex={-1}>
    <div className={styles.status} role="status">{busy&&<LoaderCircle size={15} className={styles.spin}/>} {status||"Start by finding a product offer."}</div>
    {((busy&&phase!=="tool")||(!selected&&quotes.length>0))&&<Trace steps={trace}/>}
    {!selected&&<div className={styles.panel}><div className={styles.panelHeader}><div><span className={styles.kicker}>Step 1 · Choose your evidence</span><h2>{quotes.length?"Which price is yours?":"Find a price you can trust"}</h2></div><ScanLine size={22}/></div>
      <p>These are literal price mentions or structured shopping offers, not independently verified checkout prices. Confirm product variant, market, shipping and currency.</p>
      {quotes.length===0&&<div className={styles.empty}><div className={styles.emptyGraphic}><span>BUY</span><i/><span>PER USE</span></div><h3>The answer depends on how often you use it.</h3><p>Get a real offer first. Then adjust the assumptions to explore the cost crossover.</p></div>}
      <div className={styles.offers}>{quotes.map((q,i)=><article key={i} className={styles.offer}><div><span className={styles.origin}>{q.provenance==="shopping"?"Structured offer":q.historical?"Historical price mention":"Page mention"}</span><h3>{currencyText(q.cents,currency)}</h3><strong>{q.title||q.merchant||"Source price"}</strong>{q.merchant&&<small>{q.merchant}</small>}</div><p>{q.context}</p>{q.url&&<a href={q.url} target="_blank" rel="noopener noreferrer">Check source <ExternalLink size={12}/></a>}<button disabled={busy} onClick={()=>choose(q)}>Use this price in scenario <Check size={14}/></button></article>)}</div>
    </div>}
    {selected&&<><div className={styles.reportHead}><div><span className={styles.kicker}>Step 2 · Explore the crossover</span><h2>{query}</h2><p>{currencyText(selected.cents,currency)} upfront · {selected.provenance==="manual"?"your assumption":selected.historical?"historical price mention":"selected price quote"} · {labels[market]}</p></div><div className={styles.actions}><button onClick={()=>{setSelected(null);setStatus("Choose another price or search again")}} disabled={busy}>Change offer</button><button onClick={save} disabled={busy}><Bookmark size={15}/> Save</button></div></div>
     <LayoutDetails program={program} streaming={streaming} status={status.startsWith("AI-generated")?"AI-composed layout":status.startsWith("Saved")?"Saved layout":"Validated layout"}/>
     <DecisionContext.Provider value={{inputs,change,currency,quote:selected,receipts}}><Renderer library={library} response={program} isStreaming={streaming}/></DecisionContext.Provider></>}
    {sources.length>0&&<details className={styles.panel}><summary>Discovered sources ({sources.length})</summary>{sources.map(s=><div className={styles.source} key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer"><strong>{s.title||s.url}</strong><small>{s.snippet}</small></a><button disabled={busy} onClick={()=>fetchSource(s.url)}>Read page</button></div>)}</details>}
    {!selected&&receipts.length>0&&<details className={styles.panel}><summary>Monid execution receipts</summary><ReceiptTrail receipts={receipts}/></details>}
   </div>
  </div>
 </main>
}
