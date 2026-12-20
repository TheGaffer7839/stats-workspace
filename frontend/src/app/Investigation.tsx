"use client";

import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createLibrary, defineComponent, Renderer } from "@openuidev/react-lang";
import { z } from "zod/v4";
import Link from "next/link";
import Brand from "./Brand";
import LayoutDetails from "./LayoutDetails";
import Trace,{type TraceStep} from "./Trace";
import {receiptTotals} from "./receipt-math";
import {readEntry,needsTeamScope,classifyQuestion} from "./entry-routing";
import {useRouter} from "next/navigation";
import { ArrowUpRight, ArrowRight, Search, Link2, Layers3, Plane, ChartNoAxesCombined, Database, CheckCircle2, LoaderCircle, RotateCcw, ChevronDown, ExternalLink, Wallet, Goal, Copy, Download, Bookmark, Trash2 } from "lucide-react";
import { parseMessage } from "@openuidev/lang-core";
import sample from "./sample.json";
import styles from "./investigation.module.css";
import { descriptions, layoutSchema, defaultProgram, livePlanProgram, liveRateProgram, footballProgram, validReport } from "./investigation-spec";

import { PlanContext, PlanVerdictView, DurationView, CostCurveView, PlanPricesView, ScheduleView, PlanBudgetView, PriceStressView } from "./PlanInstruments";
import { firstLongTermSwitch, optimize, money, initialBudget, type PlanSet } from "./plan-math";
import { FootballContext, FootballVerdictView, CutoffCurveView, AdjustmentControlView, TierTableView, OpponentMixView } from "./FootballInstruments";
import { blend, formatCutoff, formatPp, gridPoint, weightLabel, type FootballEvidence } from "./football-math";
import { rankSources, inspectCandidates, mergeCandidates, previewTable, discoveryQuery, type Comparison, type Candidate, type Source, type SourceCheck, type DocumentResult } from "./source-discovery";

import { AuditContext, EvidenceAuditView, ReceiptTrail, type Audit, type Receipt } from "./EvidenceInstruments";
type Evidence = {comparison:Comparison; url:string; receipts:Receipt[]};
type PlanEvidence = {data:PlanSet;url:string;receipts:Receipt[]};
type Snapshot={id:string;savedAt:string;label:string;football:FootballEvidence|null;plan:PlanEvidence|null;report:Evidence;audit:Audit|null;program:string;cutoff:number;weight:number;months:number;t:number;budget?:number;hypotheticalPrice?:number|null};
const HISTORY_KEY="breakpoint:investigations:v1";

type ReportState = {c:Comparison;t:number;change:(value:number)=>void};
const initial: ReportState = {c:sample.comparison as Comparison,t:0,change:()=>{}};
const Context = createContext<ReportState>(initial);
const segment=(c:Comparison)=>c.segment_label||"Year";
const segments=(c:Comparison)=>segment(c).toLowerCase()==="city"?"cities":segment(c).toLowerCase()==="year"?"years":"segments";
const metric=(c:Comparison)=>c.metric||"Batting average";
const rate = (v:number) => (100*v).toFixed(3)+"%";

function VerdictView(){
  const {c,t}=useContext(Context);
  const scores=c.pooled.map((v,i)=>v+(c.equal[i]-v)*t);
  const delta=scores[0]-scores[1];
  return <section className={styles.verdict} aria-live="polite">
    <div className={styles.cardHeader}><span className={styles.eyebrow}>Current answer</span><span className={styles.mode}>{t===0?"Original":t===1?"Equal "+segments(c):"Adjusted"}</span></div>
    <h2>{Math.abs(delta)<1e-12?"The rates are tied":c.groups[delta>0?0:1]+" leads"}</h2>
    <p>{metric(c)}</p>
    <div className={styles.scoreList}>{scores.map((v,i)=><div className={styles.score} key={i}><span><i style={{background:i?"#ed9b67":"var(--bp-edge)"}}/>{c.groups[i]}</span><strong>{rate(v)}</strong></div>)}</div>
    <div className={styles.verdictFoot}><span>Difference</span><strong>{(Math.abs(delta)*100).toFixed(3)} pts</strong></div>
  </section>;
}

function WeightView(){
  const {c,t,change}=useContext(Context);
  const values=[...c.pooled,...c.equal];
  const minimum=Math.min(...values),maximum=Math.max(...values);
  const low=minimum===maximum?Math.max(0,minimum-.005):minimum;
  const span=(minimum===maximum?Math.min(1,maximum+.005):maximum)-low;
  const y=(v:number)=>144-118*(v-low)/span;
  const x=(v:number)=>59+416*v;
  const ticks=Array.from({length:5},(_,i)=>low+span*i/4);
  return <section className={styles.weight}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Sensitivity</span><h2>What changes the answer?</h2></div><span className={styles.number}>{(100*t).toFixed(1)}%</span></div>
    <p>0% uses all recorded attempts. 100% gives every {segment(c).toLowerCase()} equal weight.</p>
    <div className={styles.legend}>{c.groups.map((g,i)=><span key={g}><i style={{background:i?"#cf672e":"var(--bp-accent)"}}/>{g}</span>)}</div>
    <svg className={styles.chart} viewBox="0 0 500 190" role="img" aria-label="Rates from pooled attempts to equally weighted segments">
      {ticks.map((v,i)=><g key={i}><text x="48" y={y(v)+4} textAnchor="end" fill="var(--bp-muted)" fontSize="10">{(v*100).toFixed(2)}%</text><path d={`M59 ${y(v)}H475`} stroke="var(--bp-edge)"/></g>)}
      {c.crossing!==null&&<g><path d={`M${x(c.crossing)} 17V151`} stroke="var(--bp-edge)" strokeDasharray="4 4"/><text x={Math.min(448,x(c.crossing)+7)} y="13" fontSize="10" fill="var(--bp-muted)">Tie</text></g>}
      <path d={`M${x(t)} 19V151`} stroke="var(--bp-ink)" opacity=".5"/>
      {c.pooled.map((v,i)=><g key={i} stroke={i?"#cf672e":"var(--bp-accent)"} strokeWidth="3.5" strokeLinecap="round">
        <path d={`M59 ${y(v)} L475 ${y(c.equal[i])}`}/>
        <circle cx={x(t)} cy={y(v+(c.equal[i]-v)*t)} r="5.5" fill="var(--bp-panel)"/>
      </g>)}
      <text x="59" y="175" fontSize="11" fill="var(--bp-muted)">Original mix</text><text x="475" y="175" fontSize="11" textAnchor="end" fill="var(--bp-muted)">Equal {segments(c)}</text>
    </svg>
    <label className={styles.rangeLabel}>Progress toward equal weights
      <input type="range" min="0" max="1" step="any" value={t} onChange={e=>change(e.target.valueAsNumber)}/>
    </label>
    <div className={styles.presets}>
      <button className={t===0?styles.selected:""} onClick={()=>change(0)}>All attempts</button>
      {c.crossing!==null&&<button className={Math.abs(t-c.crossing)<1e-8?styles.selected:styles.tie} onClick={()=>change(c.crossing!)}>Tie at {(100*c.crossing).toFixed(2)}%</button>}
      <button className={t===1?styles.selected:""} onClick={()=>change(1)}>Equal {segments(c)}</button>
    </div>
    {c.crossing===null&&<p>No lead reversal between these weightings.</p>}
  </section>;
}

function RecordsView(){
  const {c}=useContext(Context);
  return <section className={styles.records}><div className={styles.cardHeader}><div><span className={styles.eyebrow}>Evidence</span><h2>Source counts</h2></div><Database size={19}/></div>
    <table><thead><tr><th>{segment(c)}</th>{c.groups.map(g=><th key={g}>{g}</th>)}</tr></thead>
      <tbody>{[...c.periods,{label:"Total",counts:c.totals}].map(p=>
        <tr key={p.label}><th>{p.label}</th>{p.counts.map(([n,d],i)=>
          <td key={i}><strong>{rate(n/d)}</strong><small>{n.toLocaleString()} / {d.toLocaleString()}</small></td>)}</tr>)}</tbody></table>
  </section>;
}

function SeasonBarsView(){
  const {c}=useContext(Context);
  return <section className={styles.segmentCard}><span className={styles.eyebrow}>Breakdown</span><h2>Compare each {segment(c).toLowerCase()}</h2>
    {c.periods.map(p=><div className={styles.season} key={p.label}><strong>{p.label}</strong>
      {p.counts.map(([n,d],i)=><div key={i} className={styles.barRow}>
        <small>{c.groups[i]}</small><span className={styles.barTrack}><span style={{width:rate(n/d),background:i?"#bb551d":"#325de4"}}/></span><small>{rate(n/d)}</small>
      </div>)}</div>)}
  </section>;
}
function ExposureView(){
  const {c,t}=useContext(Context);
  return <section className={styles.exposure}><h2>Where does each group’s weight come from?</h2>
    <p>Each bar represents 100% of one group’s weight. The slider gradually makes the segment mix equal.</p>
    {c.groups.map((g,i)=><div className={styles.mixRow} key={g}><strong>{g}</strong>
      <div className={styles.mixBar}>{c.periods.map((p,j)=>{
        const w=(1-t)*p.counts[i][1]/c.totals[i][1]+t/c.periods.length;
        return <span key={p.label} style={{width:rate(w),background:mixColor(j)}} title={p.label+" · "+rate(w)} aria-label={p.label+" "+rate(w)}/>
      })}</div>
      <ul>{c.periods.map((p,j)=><li key={p.label}><span style={{background:mixColor(j)}}/>{p.label} · {rate((1-t)*p.counts[i][1]/c.totals[i][1]+t/c.periods.length)}</li>)}</ul>
    </div>)}
  </section>
}
const mixColor=(i:number)=>["#3559d9","#d85e32","#418d80","var(--bp-accent)","#c29338","#697386"][i%6];
const Exposure=defineComponent({name:"Exposure",description:descriptions.Exposure,props:z.object({}),component:ExposureView});
const SeasonBars=defineComponent({name:"SeasonBars",description:descriptions.SeasonBars,props:z.object({}),component:SeasonBarsView});
const Verdict=defineComponent({name:"Verdict",description:descriptions.Verdict,props:z.object({}),component:VerdictView});
const Weighting=defineComponent({name:"Weighting",description:descriptions.Weighting,props:z.object({}),component:WeightView});
const Records=defineComponent({name:"Records",description:descriptions.Records,props:z.object({}),component:RecordsView});
const PlanVerdict=defineComponent({name:"PlanVerdict",description:descriptions.PlanVerdict,props:z.object({}),component:PlanVerdictView});
const Duration=defineComponent({name:"Duration",description:descriptions.Duration,props:z.object({}),component:DurationView});
const CostCurve=defineComponent({name:"CostCurve",description:descriptions.CostCurve,props:z.object({}),component:CostCurveView});
const PlanPrices=defineComponent({name:"PlanPrices",description:descriptions.PlanPrices,props:z.object({}),component:PlanPricesView});
const Schedule=defineComponent({name:"Schedule",description:descriptions.Schedule,props:z.object({}),component:ScheduleView});
const FootballVerdict=defineComponent({name:"FootballVerdict",description:descriptions.FootballVerdict,props:z.object({}),component:FootballVerdictView});
const CutoffCurve=defineComponent({name:"CutoffCurve",description:descriptions.CutoffCurve,props:z.object({}),component:CutoffCurveView});
const AdjustmentControl=defineComponent({name:"AdjustmentControl",description:descriptions.AdjustmentControl,props:z.object({}),component:AdjustmentControlView});
const TierTable=defineComponent({name:"TierTable",description:descriptions.TierTable,props:z.object({}),component:TierTableView});
const OpponentMix=defineComponent({name:"OpponentMix",description:descriptions.OpponentMix,props:z.object({}),component:OpponentMixView});
const EvidenceAudit=defineComponent({name:"EvidenceAudit",description:descriptions.EvidenceAudit,props:z.object({}),component:EvidenceAuditView});
const PlanBudget=defineComponent({name:"PlanBudget",description:descriptions.PlanBudget,props:z.object({}),component:PlanBudgetView});
const PriceStress=defineComponent({name:"PriceStress",description:descriptions.PriceStress,props:z.object({}),component:PriceStressView});
const instruments=z.union([Verdict.ref,Weighting.ref,Records.ref,SeasonBars.ref,Exposure.ref,PlanVerdict.ref,Duration.ref,CostCurve.ref,PlanPrices.ref,Schedule.ref,FootballVerdict.ref,CutoffCurve.ref,AdjustmentControl.ref,TierTable.ref,OpponentMix.ref,EvidenceAudit.ref,PlanBudget.ref,PriceStress.ref]);
const Pair=defineComponent({name:"Pair",description:"Two complementary instruments side by side",props:z.object({children:z.array(instruments).length(2)}),component:({props,renderNode})=><div className={styles.pair}>{renderNode(props.children)}</div>});
const Focus=defineComponent({name:"Focus",description:"Dominant instrument with supporting controls",props:z.object({primary:instruments,support:z.array(instruments).min(1).max(2)}),component:({props,renderNode})=><div className={styles.focusLayout}><div>{renderNode(props.primary)}</div><div className={styles.focusSupport}>{renderNode(props.support)}</div></div>});
const Report=defineComponent({
  name:"Report",description:"Comparison",
  props:z.object({children:z.array(z.union([instruments,Pair.ref,Focus.ref])),layout:layoutSchema.optional()}),
  component:({props,renderNode})=><div className={props.layout==="split"?styles.split:undefined}>{renderNode(props.children)}</div>
});
const library=createLibrary({root:"Report",components:[Report,Pair,Focus,Verdict,Weighting,Records,SeasonBars,Exposure,PlanVerdict,Duration,CostCurve,PlanPrices,Schedule,FootballVerdict,CutoffCurve,AdjustmentControl,TierTable,OpponentMix,EvidenceAudit,PlanBudget,PriceStress]});


async function post(path:string,body:unknown){
  const response=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(body),signal:AbortSignal.timeout(125000)});
  const data=await response.json();
  if(!response.ok) throw Error(typeof data.detail==="string"?data.detail:"Request failed");
  return data;
}

let footballCache:FootballEvidence|null=null;
async function loadFootballPack():Promise<FootballEvidence>{
  if(footballCache)return footballCache;
  const response=await fetch("/api/backend/evidence/football",{cache:"no-store",signal:AbortSignal.timeout(15000)});
  const data=await response.json().catch(()=>null);
  if(!response.ok||!data||!Array.isArray(data?.grid?.points)||!data.grid.points.length||!Array.isArray(data?.tiers)||!data?.dataset){
    throw Error(typeof data?.detail==="string"?data.detail:"Football evidence pack unavailable");
  }
  footballCache=data as FootballEvidence;
  return footballCache;
}

const planSource="https://en-americas-support.nintendo.com/app/answers/detail/a_id/41194";
const planQuestion="When is an annual Nintendo Switch Online membership cheaper than monthly or quarterly? (US)";
const airlineSource="https://anlane611.github.io/ids702-fall23/materials/unit1/miscMLR.html";
const airlineQuestion="Historical airline data: which was more punctual, AA (Alaska Airlines) or AW (America West), across five cities?";
const example="Who had the higher batting average, Derek Jeter or David Justice, 1995–1997?";
const footballQuestion="Do teams with higher completed-pass share win more often? (Premier League 2015/16)";
export default function Investigation(){
  const router=useRouter();
  const [scopeNeeded,setScopeNeeded]=useState(false);
  const [claim,setClaim]=useState("");
  const [sourceUrl,setSourceUrl]=useState("");
  const [report,setReport]=useState<Evidence>(sample);
  const [plan,setPlan]=useState<PlanEvidence|null>(null);
  const [football,setFootball]=useState<FootballEvidence|null>(null);
  const [cutoff,setCutoff]=useState(50);
  const [weight,setWeight]=useState(0);
  const [months,setMonths]=useState(6);
  const [budget,setBudget]=useState(2000);
  const [hypotheticalPrice,setHypotheticalPrice]=useState<number|null>(null);
  const [choices,setChoices]=useState<{items:Candidate[];receipts:Receipt[];question:string;checks:SourceCheck[]}|null>(null);
  const [audit,setAudit]=useState<Audit|null>(null);
  const [pending,setPending]=useState(false);
  const [copyStatus,setCopyStatus]=useState("");
  const [history,setHistory]=useState<Snapshot[]>([]);
  const [savedAt,setSavedAt]=useState<string|null>(null);
  const [label,setLabel]=useState(footballQuestion);
  const [isLive,setIsLive]=useState(false);
  const [search,setSearch]=useState<{sources:Source[];receipts:Receipt[];claim:string;query:string;checks:SourceCheck[];candidates:Candidate[]}|null>(null);
  const [stage,setStage]=useState<"search"|"inspect"|"compose"|null>(null);
  const [flow,setFlow]=useState<"live"|"football">("football");
  const [t,change]=useState(0);
  const [program,setProgram]=useState(defaultProgram);
  const [streaming,setStreaming]=useState(false);
  const [busy,setBusy]=useState(false);
  const [booting,setBooting]=useState(true);
  const [showReport,setShowReport]=useState(true);
  const bootRef=useRef(false);
  const [preview,setPreview]=useState<string[][]>([]);
  const [message,setMessage]=useState("");
  const footballPoint=useMemo(()=>football?gridPoint(football.grid,cutoff):null,[football,cutoff]);
  let footballInsight:ReactNode=null;
  if(footballPoint){
    const rawEnd=blend(footballPoint,0), adjustedEnd=blend(footballPoint,1);
    const side=(leader:string)=>leader==="above"?"higher pass share":leader==="below"?"lower pass share":"neither side";
    const size=(gap:number)=>(Math.abs(gap)*100).toFixed(1)+" pp";
    if(rawEnd.leader!=="tied"&&adjustedEnd.leader!=="tied"&&rawEnd.leader!==adjustedEnd.leader){
      footballInsight=<p>At ≥{formatCutoff(footballPoint.threshold)} completed-pass share, <strong>{side(rawEnd.leader)}</strong> leads by {size(rawEnd.gap)} as played. Weight opponent tiers equally and <strong>{side(adjustedEnd.leader)}</strong> leads by {size(adjustedEnd.gap)}.</p>;
    }else if(rawEnd.leader==="tied"||adjustedEnd.leader==="tied"){
      footballInsight=<p>At ≥{formatCutoff(footballPoint.threshold)} completed-pass share, a comparison is tied ({formatPp(rawEnd.gap)} raw, {formatPp(adjustedEnd.gap)} adjusted).</p>;
    }else{
      footballInsight=<p>At ≥{formatCutoff(footballPoint.threshold)} completed-pass share, <strong>{side(rawEnd.leader)}</strong> leads under both the raw and tier-adjusted comparisons ({formatPp(rawEnd.gap)} raw, {formatPp(adjustedEnd.gap)} adjusted).</p>;
    }
  }
  async function streamLayout(payload:Record<string,unknown>,kind:"rates"|"plans"|"football",fallback:string){
    const requireAudit=payload.live===true;
    setStreaming(true);
    try{
      const response=await fetch("/api/investigation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),signal:AbortSignal.timeout(40000)});
      if(!response.ok||!response.body){const detail=await response.json().catch(()=>null);throw Error(typeof detail?.error==="string"?detail.error+(detail.status?" (HTTP "+detail.status+")":""):"Gateway unavailable");}
      const reader=response.body.getReader(),decoder=new TextDecoder();
      let generated="";
      while(true){
        const {done,value}=await reader.read();
        generated+=decoder.decode(value,{stream:!done});
        if(generated.length>4000){await reader.cancel();throw Error("Layout too long")}
        const content=parseMessage(generated,{streaming:!done}).content;
        if(validReport(content,kind,requireAudit))setProgram(content);
        if(done)break;
      }
      if(!validReport(generated,kind,requireAudit))throw Error("Invalid generated layout");
      setProgram(parseMessage(generated).content);setMessage("AI-generated OpenUI report");
    }catch(error){setProgram(fallback);setMessage("Default OpenUI layout · "+(error instanceof Error?error.message:"generation unavailable"));}
    finally{setStreaming(false)}
  }
  async function openFootball(question:string,fallbackToSaved=false,onData?:()=>void){
    setScopeNeeded(false);setBusy(true);setPending(true);setFlow("football");setStage("inspect");setChoices(null);setSearch(null);setPreview([]);
    setMessage("Loading curated open football evidence…");
    try{
      const data=await loadFootballPack();
      setShowReport(true);setFootball(data);setPlan(null);setAudit(null);setPending(false);setSavedAt(null);setCutoff(50);setWeight(0);setLabel(question);setIsLive(false);change(0);
      setProgram(footballProgram);setMessage("Preparing the report…");onData?.();
      setStage("compose");
      const point=gridPoint(data.grid,50);
      await streamLayout({claim:question,kind:"football",reversal:point.crossing_weight!==null,periods:point.tiers.length,segment:"opponent tier",metric:"Win rate"},"football",footballProgram);
    }catch(error){
      if(fallbackToSaved){
        setFootball(null);setPlan(null);setAudit(null);setPending(false);setReport(sample);setProgram(defaultProgram);setLabel(example);setClaim(example);setIsLive(false);
        setMessage("Football evidence pack unavailable. Showing the saved baseball example instead.");
      }else{
        setMessage((error instanceof Error?error.message.replace(/[.]+$/, ""):"Connection failed")+". Previous report retained.");
      }
    }finally{setBusy(false);setStage(null);setStreaming(false)}
  }
  useEffect(()=>{
    if(bootRef.current)return;
    bootRef.current=true;
    queueMicrotask(()=>{
      try{
        const items:unknown=JSON.parse(localStorage.getItem(HISTORY_KEY)||"[]");
        if(Array.isArray(items))setHistory(items.filter(x=>x&&typeof x.id==="string"&&typeof x.label==="string"&&typeof x.program==="string"&&typeof x.savedAt==="string").slice(0,8));
      }catch{/* Storage is optional. */}
    });
    queueMicrotask(()=>{
    const entry=readEntry(window.location.search);
    if(entry.kind==="football")void openFootball(footballQuestion,true,()=>setBooting(false)).finally(()=>setBooting(false));
    else if(entry.kind==="baseball"){reset();setBooting(false);}
    else{
      setShowReport(false);setBooting(false);setClaim(entry.question);
      void run(entry.kind==="airline"?airlineSource:undefined,entry.question);
    }
    });
    // Run once on mount; the boot ref guards React strict-mode double effects.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);
  async function checkSources(sources:Source[],question:string,prior:Receipt[],previousChecks:SourceCheck[],requireReview:boolean,priorCandidates:Candidate[]=[]){
    setStage("inspect");
    setMessage(`Checking ${sources.length} source${sources.length===1?"":"s"} for usable data…`);
    const result=await post("backend/evidence/fetch",{urls:sources.map(s=>s.url)});
    const docs=result.documents as DocumentResult[];
    const inspected=inspectCandidates(question,sources,docs,result.errors??[]);
    const checks=inspected.checks;
    const checkedUrls=new Set(checks.map(c=>c.url));
    const candidates=mergeCandidates([...priorCandidates.filter(c=>!checkedUrls.has(c.url)),...inspected.candidates]);
    const receipts=[...prior,result.receipt as Receipt];
    const allChecks=[...previousChecks.filter(p=>!checks.some(c=>c.url===p.url)),...checks];
    setSearch(current=>current&&current.claim===question?{...current,receipts,checks:allChecks,candidates}:current);
    if(!candidates.length){
      setPreview(previewTable(docs));
      setMessage("No compatible comparison in these sources. Try another source or refine the question.");
      return {receipts,checks:allChecks,candidates};
    }
    if(requireReview||candidates.length>1){
      setChoices({items:candidates,receipts,question,checks:allChecks});
      setMessage("Review the extracted comparison before generating your report.");
      return;
    }
    await compose(candidates[0],receipts,question,candidates,allChecks);
  }
  async function run(url?:string,questionOverride?:string,batch?:Source[]){
    const requested=(questionOverride??claim).trim();
    if(!url&&!batch&&classifyQuestion(requested)==="ownership"){router.push("/decision?product="+encodeURIComponent(requested));return;}
    if(!url&&!batch&&needsTeamScope(requested)){setScopeNeeded(true);setSearch(null);setChoices(null);setPreview([]);setPending(true);setMessage("");return;}
    setScopeNeeded(false);setPending(true);setFlow("live");setBusy(true);setPreview([]);setChoices(null);
    try{
      if(!url&&!batch){
        setSearch(null);setFlow("live");setStage("search");
        setMessage("Searching via Monid…");
        const question=(questionOverride??claim).trim();
        const query=discoveryQuery(question);
        const result=await post("backend/evidence/search",{claim:query});
        const sources=rankSources(question,result.sources);
        const receipts=[result.receipt as Receipt];
        setSearch({sources,receipts,claim:question,query,checks:[],candidates:[]});
        if(!sources.length){setMessage("No readable HTML sources found. Try a specific source URL.");return;}
        const first=await checkSources(sources.slice(0,3),question,receipts,[],true);
        if(first&&!first.candidates.length&&sources.length>3){
          setMessage("First sources did not contain usable comparisons. Checking the next three…");
          await checkSources(sources.slice(3,6),question,first.receipts,first.checks,true,first.candidates);
        }
        return;
      }
      const question=questionOverride??search?.claim??claim;
      const sources=batch??[search?.sources.find(s=>s.url===url)??{url:url!}];
      await checkSources(sources,question,questionOverride?[]:search?.receipts??[],questionOverride?[]:search?.checks??[],true,questionOverride?[]:search?.candidates??[]);
    }catch(error){
      setMessage((error instanceof Error?error.message.replace(/[.]+$/, ""):"Connection failed")+". Previous report retained.");
    }finally{setBusy(false);setStage(null)}
  }
  async function compose(selected:Candidate,receipts:Receipt[],question:string,candidates:Candidate[],checks:SourceCheck[]){
      setStage("compose");
      const kind=selected.plan?"plans":"rates";
      setShowReport(true);setFootball(null);
      if(selected.plan){setPlan({data:selected.plan,url:selected.url,receipts});setMonths(6);setBudget(initialBudget(selected.plan));setHypotheticalPrice(null);}
      else if(selected.comparison){setPlan(null);setReport({comparison:selected.comparison,url:selected.url,receipts});}
      else return;
      setChoices(null);setSearch(null);setLabel(question);setIsLive(true);setPending(false);setSavedAt(null);setAudit({selected,candidates,checks,receipts});
      change(0);setProgram(kind==="plans"?livePlanProgram:liveRateProgram);
      setMessage("Preparing the report…");
      const payload=selected.plan?{claim:question,kind,live:true,sources:checks.length,periods:selected.plan.plans.length,segment:selected.plan.region,metric:"Subscription cost"}:
        {claim:question,kind,live:true,sources:checks.length,reversal:selected.comparison!.crossing!==null,periods:selected.comparison!.periods.length,segment:segment(selected.comparison!),metric:metric(selected.comparison!)};
      try{await streamLayout(payload,kind,kind==="plans"?livePlanProgram:liveRateProgram);}finally{setStage(null)}
  }

  const reset=()=>{setScopeNeeded(false);setShowReport(true);setFootball(null);setPlan(null);setAudit(null);setPending(false);setSavedAt(null);setChoices(null);setSearch(null);setClaim(example);setPreview([]);setReport(sample);setProgram(defaultProgram);change(0);setMessage("");setCopyStatus("");setLabel(example);setIsLive(false);setCutoff(50);setWeight(0)};
  const runPreset=(url:string,question:string)=>{setClaim(question);setSearch(null);void run(url,question)};
  const remaining=search?.sources.filter(s=>!search.checks.some(c=>c.url===s.url))??[];
  const longTermSwitch=plan?firstLongTermSwitch(plan.data.plans):null;
  const crossing=report.comparison.crossing;
  const initialLeader=report.comparison.pooled[0]>=report.comparison.pooled[1]?report.comparison.groups[0]:report.comparison.groups[1];
  const adjustedLeader=report.comparison.equal[0]>=report.comparison.equal[1]?report.comparison.groups[0]:report.comparison.groups[1];
  function persistHistory(items:Snapshot[]){
    try{localStorage.setItem(HISTORY_KEY,JSON.stringify(items));setHistory(items);return true;}
    catch{setCopyStatus("Browser storage is full or disabled. Export the finding instead.");return false;}
  }
  function saveFinding(){
    const item:Snapshot={id:crypto.randomUUID(),savedAt:new Date().toISOString(),label,football,plan,report,audit,program,cutoff,weight,months,t,budget,hypotheticalPrice};
    if(persistHistory([item,...history].slice(0,8)))setCopyStatus("Investigation saved on this device");
  }
  function reopen(item:Snapshot){
    const kind=item.football?"football":item.plan?"plans":"rates";
    if(!validReport(item.program,kind,!!item.audit)){setCopyStatus("Saved investigation is incompatible with this version.");return;}
    setShowReport(true);setFootball(item.football);setPlan(item.plan);setReport(item.report);setAudit(item.audit);setProgram(item.program);
    setLabel(item.label);setClaim(item.label);setSavedAt(item.savedAt);setIsLive(false);
    setCutoff(item.cutoff);setWeight(item.weight);setMonths(item.months);change(item.t);setBudget(item.budget??(item.plan?initialBudget(item.plan.data):2000));setHypotheticalPrice(item.hypotheticalPrice??null);
    setPending(false);setSearch(null);setChoices(null);setPreview([]);setMessage("Reopened saved investigation · no new Monid calls");setCopyStatus("");
  }
  function finding(){
    if(football&&footballPoint){
      const v=blend(footballPoint,weight);
      return [label, "Completed-pass share cutoff: "+formatCutoff(cutoff)+"; opponent tier adjustment: "+weightLabel(weight),
        "Higher share: "+rate(v.above)+"; lower share: "+rate(v.below)+"; gap: "+formatPp(v.gap),
        "Descriptive association, not causation. "+football.dataset.competition+" "+football.dataset.season+"; "+football.dataset.source_repo+"/tree/"+football.dataset.source_commit].join("\n");
    }
    if(plan){
      const best=optimize(plan.data.plans,months);
      return [label,months+" months of "+plan.data.tier+" access in "+plan.data.region+": "+money(best.cents,plan.data.currency),
        "Purchase schedule: "+best.counts.flatMap((count,i)=>count?[count+" × "+plan.data.plans[i].months+"-month term"]:[]).join(", "),
        "Assumes unchanged prices, same tier, continuous access; excludes taxes and promotions.",plan.url].join("\n");
    }
    const c=report.comparison, scores=c.pooled.map((v,i)=>v+(c.equal[i]-v)*t);
    return [label,metric(c)+" · "+weightLabel(t)+" equal-segment reweighting",c.groups.map((g,i)=>g+": "+rate(scores[i])).join("; "),
      "Descriptive comparison; verify source scope.",report.url].join("\n");
  }
  async function copyFinding(){
    try{await navigator.clipboard.writeText(finding());setCopyStatus("Copied finding and source");}
    catch{setCopyStatus("Clipboard unavailable; use Export instead.");}
  }
  function exportFinding(){
    const blob=new Blob([finding()+"\n\n"+JSON.stringify({schema:"breakpoint-investigation-v1",label,mode:savedAt?"saved":football?"curated":isLive?"live":"saved",settings:{cutoff,weight,months,t,budget,hypotheticalPrice},evidence:football??plan??report,audit,openui:program},null,2)],{type:"text/plain"});
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");a.href=url;a.download="breakpoint-investigation.txt";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const searched=(search?.receipts??choices?.receipts??(stage==="compose"&&!pending?audit?.receipts:undefined)??[]).some(r=>r.endpoint==="/free/search");
  const trace:TraceStep[]=flow==="football"?[
    {label:"Load dataset",state:stage==="inspect"?"active":"done"},
    {label:"Compose report",state:stage==="compose"?"active":"pending"}
  ]:[
    {label:"Find sources",state:stage==="search"?"active":searched?"done":"skipped",description:search?search.sources.length+" sources found":undefined},
    {label:"Inspect data",state:stage==="inspect"?"active":choices||stage==="compose"?"done":"pending",description:choices?choices.checks.length+" sources checked":undefined},
    {label:"Review evidence",state:choices?"review":stage==="compose"?"done":"pending"},
    {label:"Build report",state:stage==="compose"?"active":"pending"}
  ];
  return <main className={styles.page}>
    <a className="bp-skip" href="#investigation-content">Skip to investigation</a>
    <header className={styles.topbar}>
      <Brand/>
      <div className={styles.topActions}><Link href="/">New question</Link><Link href="/decision">Buy vs pay per use <ArrowUpRight size={15}/></Link><Link href="/lab">Analysis lab <ArrowUpRight size={15}/></Link></div>
    </header>
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <div className={styles.sideHeading}>Explore</div>
        <Link className={styles.decisionLink} href="/decision"><span className={styles.caseIcon}><Wallet size={18}/></span><span><strong>Buy or keep paying?</strong><small>Live product prices · usage crossover</small></span><ArrowUpRight size={13}/></Link>
        <button className={styles.caseButton} disabled={busy} onClick={()=>{setClaim(footballQuestion);void openFootball(footballQuestion)}}>
          <span className={styles.caseIcon}><Goal size={18}/></span><span><strong>Football possession</strong><small>Saved case · 380 matches</small></span>
        </button>
        <button className={styles.caseButton} disabled={busy} onClick={()=>{setClaim(planQuestion);void run(undefined,planQuestion)}}>
          <span className={styles.caseIcon}><Wallet size={18}/></span><span><strong>Subscription costs</strong><small>Live search · monthly vs annual</small></span>
        </button>
        <button className={styles.caseButton} disabled={busy} onClick={()=>runPreset(sample.url,example)}>
          <span className={styles.caseIcon}><ChartNoAxesCombined size={18}/></span><span><strong>Baseball</strong><small>Batting averages</small></span>
        </button>
        <button className={styles.caseButton} disabled={busy} onClick={()=>runPreset(airlineSource,airlineQuestion)}>
          <span className={styles.caseIcon}><Plane size={18}/></span><span><strong>Airline punctuality</strong><small>Historical flight data</small></span>
        </button>
        <button className={styles.reset} onClick={reset} disabled={busy}><RotateCcw size={15}/> Load saved example</button>
        {!!history.length&&<div className={styles.history}><div className={styles.sideHeading}>Saved investigations</div>{history.map(item=><div key={item.id} className={styles.historyRow}><button title={item.label} disabled={busy} onClick={()=>reopen(item)}><Bookmark size={14}/><span>{item.label}</span></button><button aria-label={"Remove "+item.label} onClick={()=>persistHistory(history.filter(x=>x.id!==item.id))}><Trash2 size={13}/></button></div>)}</div>}
        <div className={styles.sideBottom}><Layers3 size={18}/><strong>Evidence first.</strong><p>Monid retrieves live sources and pinned open-data packs cover match-level evidence. Tested calculations power the result. OpenUI composes your workspace.</p><a href="/breakpoint.html">Offline example <ArrowUpRight size={13}/></a></div>
      </aside>
      <div className={styles.workspace} id="investigation-content" tabIndex={-1}>
        {(!showReport||pending||booting||choices)&&<div className={styles.intro}><div><h1>What do you want to compare?</h1><p>Ask a question, confirm the evidence, then explore what changes the answer.</p></div></div>}
        <div className={styles.composer+(showReport&&!pending&&!choices&&!booting?" "+styles.compactComposer:"")}>
          <form onSubmit={e=>{e.preventDefault();void run()}} className={styles.claimForm}>
            <Search size={20}/><textarea aria-label="Claim" onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} name="claim" autoComplete="off" placeholder="When does a Nintendo Switch Online annual membership become cheaper?" required minLength={3} maxLength={400} rows={2} value={claim} disabled={busy}
              onChange={e=>{setClaim(e.target.value);setScopeNeeded(false);setPreview([]);setChoices(null);setSearch(null);setMessage("");setCopyStatus("")}}/>
            <button className={styles.primary} disabled={busy||claim.trim().length<3}>{busy?<LoaderCircle className={styles.spin} size={17}/>:<ArrowRight size={17}/>} Investigate</button>
          </form>
          <details className={styles.urlDetails}><summary><Link2 size={14}/> Use a specific source <ChevronDown size={14}/></summary>
            <form onSubmit={e=>{e.preventDefault();setSearch(null);void run(sourceUrl,claim)}} className={styles.urlForm}>
              <input aria-label="Source URL" name="source-url" autoComplete="off" type="url" placeholder="https://…" required value={sourceUrl} onChange={e=>setSourceUrl(e.target.value)} disabled={busy}/>
              <button disabled={busy||!sourceUrl.trim()}>Analyze URL</button>
            </form>
          </details>
          <div className={styles.composerFoot}><span><span className={styles.onlineDot}/> Monid live discovery · free endpoints only</span><button type="button" disabled={busy} onClick={()=>{setClaim(planQuestion);void run(undefined,planQuestion)}}>Try a live investigation <ArrowUpRight size={12}/></button></div>
        </div>
        {(busy||choices)&&<Trace steps={trace}/>}
        <div className={styles.status+(showReport&&!pending&&!choices&&!booting?" "+styles.compactStatus:"")} role="status">{busy&&<LoaderCircle className={styles.spin} size={15}/>} {message||null}</div>
        {scopeNeeded&&<div className={styles.sources}><h2>Which teams should we compare?</h2><p className={styles.sourceHint}>Choose two teams, a competition or format, and a time range. Breakpoint compares matched win counts across periods; it does not yet produce a full league leaderboard.</p><button onClick={()=>{setClaim("India vs Australia Test cricket win rates by year");setScopeNeeded(false);void run(undefined,"India vs Australia Test cricket win rates by year")}}>Try India vs Australia <ArrowRight size={14}/></button> <button onClick={()=>{setScopeNeeded(false);document.querySelector<HTMLTextAreaElement>('textarea[name="claim"]')?.focus()}}>Refine question</button></div>}
        {preview.length>0&&<details className={styles.evidence}><summary>Inspect rejected source table</summary>
          <table><tbody>{preview.map((row,i)=><tr key={i}>{row.slice(0,12).map((cell,j)=>
            <td key={j}>{cell.slice(0,100)}</td>)}</tr>)}</tbody></table></details>}
        {choices&&<div className={styles.sources}>
          <div className={styles.cardHeader}><div><h2>Review the evidence</h2><p className={styles.sourceHint}>Select the data that matches your question. Verify the source, scope and prices or counts before proceeding.</p></div><Database size={20}/></div>
          {choices.items.map((item,i)=><div className={styles.candidate} key={item.url+":"+item.table+":"+i}>
            <div className={styles.cardHeader}><div><strong>{item.plan?item.plan.region+" · "+item.plan.tier+" membership":item.comparison?.groups.join(" vs ")}</strong><small>{item.plan?item.plan.plans.length+" subscription terms":item.comparison?.periods.length+" "+segments(item.comparison!)} · {item.match}</small></div><button disabled={busy} onClick={async()=>{setBusy(true);try{await compose(item,choices.receipts,choices.question,choices.items,choices.checks)}finally{setBusy(false)}}}>Use data <ArrowRight size={14}/></button></div>
            <div className={styles.candidateStats}>{item.plan?item.plan.plans.map(p=><div key={p.months}><small>{p.months} mo</small><strong>{money(p.cents,item.plan!.currency)}</strong></div>):item.comparison?.groups.map((g,j)=><div key={g}><small>{g}</small><strong>{rate(item.comparison!.pooled[j])}</strong></div>)}</div>
            <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title||new URL(item.url).hostname} <ExternalLink size={12}/></a>
            <details><summary>Preview source table {item.table}</summary><div className={styles.previewTable}><table><tbody>{item.rows.slice(0,5).map((row,j)=><tr key={j}>{row.slice(0,10).map((cell,k)=><td key={k}>{cell.slice(0,100)}</td>)}</tr>)}</tbody></table></div></details>
          </div>)}
          {!!remaining.length&&<button disabled={busy} onClick={()=>run(undefined,undefined,remaining.slice(0,3))}><Search size={14}/> Check {Math.min(remaining.length,3)} more sources</button>}
        </div>}
        {search&&<details className={styles.sources} open={!choices&&(!busy||stage==="inspect")}>
          <summary className={styles.searchSummary}><strong>Source discovery</strong><span>{search.checks.length}/{search.sources.length} checked · USD {receiptTotals(search.receipts).recorded.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:6})}</span></summary>
          <p className={styles.sourceHint}>Search: {search.query}</p>
          {search.sources.map(s=>{const checked=search.checks.find(c=>c.url===s.url);return <div className={styles.sourceRow} key={s.url}><Database size={17}/><a href={s.url} target="_blank" rel="noopener noreferrer">{s.title||s.url}{s.snippet&&<p>{s.snippet}</p>}<small>{new URL(s.url).hostname}</small>{checked&&<small className={checked.status==="matched"?styles.matchGood:styles.matchBad}>{checked.detail}</small>}</a><button disabled={busy} onClick={()=>run(s.url)}>{checked?"Retry":"Inspect"} <ArrowRight size={13}/></button></div>})}
          {search.claim===planQuestion&&!busy&&<button onClick={()=>runPreset(planSource,planQuestion)}>Use the official pricing page directly <ArrowUpRight size={13}/></button>}
          {!!remaining.length&&!busy&&<button className={styles.primary} onClick={()=>run(undefined,undefined,remaining.slice(0,3))}>Inspect next {Math.min(3,remaining.length)} sources <ArrowRight size={14}/></button>}
          <details className={styles.discoveryReceipt}><summary>Monid operations</summary><ReceiptTrail receipts={search.receipts}/></details>
        </details>}
        {!booting&&showReport&&pending&&stage!=="compose"&&<p className={styles.previousReport}>Previous report · Results below are not an answer to the new investigation.</p>}
        {booting?<div className={styles.bootCard}><LoaderCircle className={styles.spin} size={18}/> Loading curated football evidence…</div>:showReport?<>
        {football?<>
          <div className={styles.reportHeader}>
            <div>
              <div className={styles.sourceState}><CheckCircle2 size={15}/>Saved case study <span>·</span>{football.dataset.source} · {football.dataset.competition} {football.dataset.season}<span>·</span>{football.dataset.match_count} matches</div>
              <h2>{label}</h2><p>{football.dataset.metric} as a possession proxy · win rate above vs below the cutoff</p>
            </div>
            {footballPoint&&<div className={styles.breakpoint}><span>{footballPoint.crossing_weight!==null?"Equal-tier reweighting ties at":"No tier-adjustment tie here"}</span><strong>{footballPoint.crossing_weight!==null?weightLabel(footballPoint.crossing_weight):"—"}</strong></div>}
          </div>
          <div className={styles.insight}><span className={styles.insightIcon}>↗</span>{footballInsight}</div>
        </>:plan?<div className={styles.reportHeader}><div><div className={styles.sourceState}><CheckCircle2 size={15}/>{savedAt?"Saved investigation":"Live evidence"} · {plan.data.plans.length} subscription terms</div><h2>{label}</h2><p>{plan.data.region} · {plan.data.tier} membership · {plan.data.currency}</p></div>{longTermSwitch!==null&&<div className={styles.breakpoint}><span>First longest-term win</span><button className={styles.breakpointButton} onClick={()=>setMonths(longTermSwitch)}>{longTermSwitch} mo <ArrowUpRight size={14}/></button></div>}</div>:<>
          <div className={styles.reportHeader}><div><div className={styles.sourceState}><CheckCircle2 size={15}/>{isLive?"Live evidence":"Saved evidence"}<span>·</span>{report.comparison.periods.length} {segments(report.comparison)}</div><h2>{label}</h2><p>{report.comparison.groups.join(" vs ")} · {metric(report.comparison)}</p></div>
            {crossing!==null&&<div className={styles.breakpoint}><span>Ranking flips at</span><strong>{(100*crossing).toFixed(2)}%</strong></div>}
          </div>
          {crossing!==null&&<div className={styles.insight}><span className={styles.insightIcon}>↗</span><p><strong>{initialLeader}</strong> leads overall, but <strong>{adjustedLeader}</strong> leads when each {segment(report.comparison).toLowerCase()} is weighted equally.</p></div>}
        </>}
        <div className={styles.reportActions}>{savedAt&&<small>Saved {new Date(savedAt).toLocaleDateString()}</small>}<span role="status" className={styles.sourceHint}>{copyStatus}</span><button onClick={saveFinding} disabled={busy}><Bookmark size={14}/> Save</button><button onClick={copyFinding}><Copy size={14}/> Copy finding</button><button onClick={exportFinding}><Download size={14}/> Export evidence</button></div>
        <LayoutDetails program={program} streaming={streaming} status={savedAt?"Saved layout":message.startsWith("AI-generated")?"AI-composed layout":"Validated layout"}/>
        <div className={styles.generatedCanvas} data-kind={football?"football":plan?"plans":"rates"}>
        <AuditContext.Provider value={{audit,select:(candidate)=>{
          if(!audit||busy)return;
          // Same report kind and dimensions, chosen explicitly by the user.
          if(candidate.plan){setPlan({data:candidate.plan,url:candidate.url,receipts:audit.receipts});setHypotheticalPrice(null);setBudget(initialBudget(candidate.plan));}
          else if(candidate.comparison)setReport({comparison:candidate.comparison,url:candidate.url,receipts:audit.receipts});
          setAudit({...audit,selected:candidate});setCopyStatus("");
        }}}>
        {football?<FootballContext.Provider value={{data:football,threshold:cutoff,weight,changeThreshold:setCutoff,changeWeight:setWeight}}><Renderer library={library} response={program} isStreaming={streaming}/></FootballContext.Provider>:plan?<PlanContext.Provider value={{data:plan.data,months,change:setMonths,budget,changeBudget:setBudget,hypotheticalPrice,changeHypotheticalPrice:setHypotheticalPrice}}><Renderer library={library} response={program} isStreaming={streaming}/></PlanContext.Provider>:<Context.Provider value={{c:report.comparison,t,change}}>
          <Renderer library={library} response={program} isStreaming={streaming}/>
        </Context.Provider>}
        </AuditContext.Provider>
        </div>
        {football?<details className={styles.evidence}>
          <summary><Database size={17}/> Dataset, method and limits <ChevronDown size={15}/></summary>
          <div className={styles.provenance}><dl>
            <dt>Evidence</dt><dd>{football.dataset.attribution} <a href={football.dataset.source_repo} target="_blank" rel="noopener noreferrer">{football.dataset.source} repository <ExternalLink size={11}/></a> · <a href={football.dataset.media_pack_url} target="_blank" rel="noopener noreferrer">Media pack <ExternalLink size={11}/></a></dd>
            <dt>Coverage</dt><dd>{football.dataset.competition} {football.dataset.season} · {football.dataset.match_count} matches · {football.dataset.team_match_count} team-match rows</dd>
            <dt>Pinned source</dt><dd><a href={football.dataset.source_repo+"/tree/"+football.dataset.source_commit} target="_blank" rel="noopener noreferrer">Commit {football.dataset.source_commit.slice(0,10)} <ExternalLink size={11}/></a> · {football.dataset.source_files.join(" + ")}</dd>
            <dt>Metric</dt><dd>{football.dataset.metric_definition}</dd>
            <dt>Outcome</dt><dd>{football.dataset.outcome_definition}</dd>
            <dt>Opponent tier</dt><dd>{football.dataset.tier_definition}</dd>
            <dt>Limits</dt><dd>One season, descriptive not causal. Completed-pass share is a proxy for possession. Final-table tiers are season-long and partly reflect these matches; venue, red cards, game state and score effects are not adjusted. No confidence intervals are shown. Verify definitions before reusing the conclusion.</dd>
            <dt>Built</dt><dd><code>{football.dataset.builder}</code> · {football.dataset.built_at}</dd>
          </dl></div>
        </details>:!audit&&<details className={styles.evidence}><summary><Database size={17}/> Evidence and Monid costs <ChevronDown size={15}/></summary>
          <a href={plan?.url??report.url} target="_blank" rel="noopener noreferrer">{plan?.url??report.url} <ExternalLink size={13}/></a>
          {(plan?.receipts??report.receipts).map((r,i)=><div className={styles.receipt} key={i}><span>{r.provider} {r.endpoint}</span><strong>USD {r.reported_cost.value}</strong><small>{r.completed_at}</small>{r.selection&&<div className={styles.toolSteps}><span>Discover · {r.selection.discovery_rank===null?"approved endpoint fallback":"rank "+r.selection.discovery_rank}</span><span>Inspect · USD {r.selection.inspected_price.amount.value}</span><span>Run · verified USD {r.reported_cost.value}</span>{r.run_id&&<small>Run {r.run_id}</small>}</div>}</div>)}
          <p>Verify that the source and extracted values match your question before using the conclusion.</p>
        </details>}
        </>:null}
      </div>
    </div>
  </main>;
}
