"use client";
import {useEffect,useRef,useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight,ArrowUpRight,Database,Search,Table2,ScanLine,LoaderCircle} from "lucide-react";
import Brand from "../Brand";
import EntityComparison, {type EntityData} from "../EntityComparison";
import Trace from "../Trace";
import {ReceiptTrail,type Receipt} from "../EvidenceInstruments";
import {API_BASE_URL} from "@/lib/api";
import {saveSourceSnapshot,sourceEndpoint,type SourceSnapshot} from "@/lib/catalogue";
import styles from "./discovery.module.css";
import {evidenceTakeaway, chooseDataStep} from "./evidence-summary";
import {firstStep,lookupComparison,lookupReady,measuredComparison,parseComparisonQuestion,vagueComparison,type Goal,type LookupInput,type LookupResult} from "./comparison-lookup";

type Source={url:string;title?:string;snippet?:string};
type SearchResult={status:"sources";research:boolean;search_id:string;question:string;sources:Source[];receipt:Receipt};
type ScopeResult={status:"needs_measurement";question:string;message:string;clarification?:boolean};
type Preview={preview_id:string;columns:string[];sample:string[][];n:number;table:string;format:string;url:string;comparison?:EntityData|null};
type PreviewResult={previews:Preview[];receipt:Receipt;title?:string;url:string};
type ReadResult={url:string;title?:string;passages:{quote:string;clipped:boolean;quantities:string[]}[];truncated:boolean;receipt:Receipt};
type Imported=Omit<SourceSnapshot,"origin"|"why">;
async function call<T>(path:string,data:unknown,timeout=125000):Promise<T>{
 const response=await fetch(`${API_BASE_URL}/evidence/${path}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal:AbortSignal.timeout(timeout)});
 const result=await response.json().catch(()=>null);
 if(!response.ok||!result)throw Error(typeof result?.detail==="string"?result.detail:`Request failed (${response.status})`);
 return result;
}
export default function DiscoveryPage({initial,auto=false}:{initial:string;auto?:boolean}){
 const router=useRouter();
 const initialSubmitted=useRef(false);
 const [decision,setDecision]=useState<LookupInput|null>(null);
 const [question,setQuestion]=useState(initial),[search,setSearch]=useState<SearchResult|null>(null),[review,setReview]=useState<PreviewResult|null>(null),[reading,setReading]=useState<ReadResult|null>(null),[receipts,setReceipts]=useState<Receipt[]>([]),[index,setIndex]=useState<number|null>(null),[busy,setBusy]=useState<"search"|"preview"|"read"|"import"|null>(null),[error,setError]=useState(""),[scope,setScope]=useState<ScopeResult|null>(null);
 async function find(research=false){if(question.trim().length<3)return;setDecision(null);setSearch(null);setReview(null);setReading(null);setIndex(null);setReceipts([]);setError("");setScope(null);if(!research&&vagueComparison(question)){setScope({status:"needs_measurement",question,message:"Name the two things you want to compare and what matters to you.",clarification:true});return;}
 const selected=!research&&!measuredComparison(question)?parseComparisonQuestion(question):null;
 if(selected){setDecision(selected);return;}
 if(!research&&/^(?:who is the )?(?:best|top|leading)\b/i.test(question.trim())){
  setScope({status:"needs_measurement",question,message:"I can’t verify a ranking for that question in this workspace. Try naming two options and what you want to compare.",clarification:true});return;
 }
 setBusy("search");try{const result=await call<SearchResult|ScopeResult>("discover",{question:question.trim(),research});if(result.status==="needs_measurement"){setScope(result);return;}setSearch(result);setReceipts([result.receipt]);if(!result.research&&result.sources.length&&parseComparisonQuestion(result.question)){setIndex(0);setBusy("preview");try{const first=await call<PreviewResult>("preview",{search_id:result.search_id,index:0});setReview(first);setReceipts(r=>[...r,first.receipt]);}catch{setIndex(null);}}}catch(e){setError(e instanceof Error?e.message:"Search unavailable");}finally{setBusy(null);}}
 async function inspect(i:number){if(!search)return;setIndex(i);setReview(null);setReading(null);setError("");setBusy("preview");try{const result=await call<PreviewResult>("preview",{search_id:search.search_id,index:i});setReview(result);setReceipts(r=>[...r,result.receipt]);}catch(e){setError(e instanceof Error?e.message:"Source unavailable");}finally{setBusy(null);}}
 async function read(i:number){if(!search)return;setIndex(i);setReview(null);setReading(null);setError("");setBusy("read");try{const result=await call<ReadResult>("read",{search_id:search.search_id,index:i});setReading(result);setReceipts(r=>[...r,result.receipt]);}catch(e){setError(e instanceof Error?e.message:"Source unavailable");}finally{setBusy(null);}}
 async function importTable(preview:Preview){setError("");setBusy("import");try{const result=await call<Imported>("import",{preview_id:preview.preview_id});saveSourceSnapshot({...result,origin:"monid",why:"Source table selected by you. The answer is limited to the observations present in this dataset."});router.push("/source?ds="+result.dataset_id);}catch(e){setError(e instanceof Error?e.message:"Could not import this table");setBusy(null);}}
 useEffect(()=>{
  if(initialSubmitted.current||!auto||initial.trim().length<3)return;
  initialSubmitted.current=true;
  void Promise.resolve().then(()=>find());
  // This is a one-shot handoff from Start; subsequent questions use the form.
  // eslint-disable-next-line react-hooks/exhaustive-deps
 },[initial,auto]);
 const requested=search&&!search.research?parseComparisonQuestion(search.question):null;
 const labels=requested?.subjects??null;
 const matched=labels?review?.previews.find(p=>p.comparison):undefined;
 const matchUrl=matched?sourceEndpoint(matched.url):null;
 const take=reading?evidenceTakeaway(reading.title,reading.passages,!!labels):null;
 const dataStep=chooseDataStep({research:!!search?.research,comparison:!!labels,matched:!!matched,reading:!!reading,previewCount:review?.previews.length??0,busy});
 return <main className={styles.page}>
  <header className={styles.header}><Brand/><Link href="/">New question <ArrowRight size={15}/></Link></header>
  <div className={styles.workspace}>
   <div className={styles.intro}><span><Database size={16}/> Breakpoint</span><h1>Compare two options.</h1><p>Ask a question. We’ll check both sides and show what we can support.</p></div>
   <form className={styles.search} onSubmit={e=>{e.preventDefault();void find();}}><label htmlFor="discovery-question">Question</label><textarea id="discovery-question" onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} rows={2} maxLength={400} value={question} disabled={!!busy} onChange={e=>{setQuestion(e.target.value);setDecision(null);setSearch(null);setReview(null);setReading(null);setIndex(null);setReceipts([]);setError("");setScope(null)}}/><button disabled={!!busy||question.trim().length<3}>{busy==="search"?<LoaderCircle className={styles.spin} size={17}/>:<Search size={17}/>} Compare</button></form>
   {decision&&<ComparisonLookup key={question} initial={decision} firstAnswer/>}
   {decision?null:scope?<section className={styles.scope} role="status"><h2>{scope.clarification?"What are you comparing?":"A question that needs a different approach"}</h2><p>{scope.message}</p><p>No sources were fetched and no calculation was run.</p>{!scope.clarification&&<button onClick={()=>void find(true)}>Research this question <ArrowRight size={14}/></button>}<div className={styles.scopeExamples}><span>Try a measurable question:</span>{["How has global temperature changed over time?","How do LeBron and Wembanyama compare in points per game?"].map(q=><button key={q} onClick={()=>{setQuestion(q);setScope(null);}}>{q} <ArrowRight size={14}/></button>)}</div></section>:<Trace steps={[{label:"Discover sources",state:busy==="search"?"active":search?"done":"pending",description:search?`${search.sources.length} results`:undefined},{label:"Inspect source",state:busy==="preview"||busy==="read"?"active":review||reading?"done":search?"review":"pending"},dataStep,{label:search?.research?"Source review":"Calculate answer",state:search?.research&&reading?"done":"pending"}]}/>}
   {error&&<div role="alert" className={styles.notice}><strong>Could not complete this step</strong><p>{error}</p><Link href="/text">Bring your own data <ArrowUpRight size={13}/></Link></div>}
   {labels&&<section className={styles.comparison} aria-label="Comparison answer">
    <div className={styles.answerHeader}><span>Comparison</span><h2>{labels.join(" vs ")}</h2></div>
    {matched?.comparison?<><EntityComparison key={matched.preview_id} data={matched.comparison} question={search?.question}/>
     {matchUrl&&<p className={styles.answerNote}>Source-reported observations from <a href={matchUrl.href} target="_blank" rel="noreferrer">{matchUrl.label} <ArrowUpRight size={13}/></a>.</p>}</>:
     <><p className={styles.answerNote} role="status">{busy==="preview"?"Checking the selected source for comparable values…":"No comparable values verified yet. Inspect another source or provide a table; search snippets alone don’t establish a winner."}</p>
      <div className={styles.answerCards}>{labels.map((label,i)=><article key={i}><h3>{label}</h3><p>{busy==="preview"?"Checking evidence":"Not verified"}</p></article>)}</div></>}
   {requested&&!matched?.comparison&&<ComparisonLookup key={search?.search_id} initial={requested}/>}
   </section>}
   {search&&<div className={styles.columns}>
    <section className={styles.results} id="discovered-sources" tabIndex={-1} aria-label="Discovered sources"><h2>Sources <small>{search.sources.length}</small></h2><p>{search.research?"Read the original source passages.":"Choose one to inspect. Search results are not verified datasets."}</p>
     {!search.sources.length&&<div className={styles.notice}>No public sources found. Try a more specific question or <Link href="/text">paste a table</Link>.</div>}
     {search.sources.map((src,i)=>{const url=sourceEndpoint(src.url);return <article className={styles.result} data-selected={index===i} key={src.url}>
       <div className={styles.resultTitle}><span>{url?.label??"Public source"}</span>{url&&<a aria-label="Open original source" href={url.href} target="_blank" rel="noreferrer"><ArrowUpRight size={15}/></a>}</div>
       <h3>{src.title||url?.label||"Source"}</h3>{src.snippet&&<p>{src.snippet}</p>}
       <div className={styles.sourceActions}>{!search.research&&<button disabled={!!busy} onClick={()=>void inspect(i)}>{busy==="preview"&&index===i?<LoaderCircle size={15} className={styles.spin}/>:<ScanLine size={15}/>} {index===i&&review?"Inspect again":"Inspect data"}</button>}<button disabled={!!busy} onClick={()=>void read(i)}>{busy==="read"&&index===i?<LoaderCircle size={15} className={styles.spin}/>:<ArrowUpRight size={15}/>} Read source</button></div>
     </article>})}
    </section>
    <section className={styles.review} aria-label="Source table review"><h2>{reading||search.research?"Source evidence":"Review observations"}</h2>
      {!review&&!reading&&<div className={styles.empty}><Table2 size={24}/><strong>{busy==="preview"||busy==="read"?"Reading selected source…":"Select a source"}</strong><p>{busy==="preview"||busy==="read"?"Monid checks the free fetch tool before retrieving the page.":search.research?"Relevant excerpts from the selected page will appear here.":"The actual extracted headers and rows will appear here before anything is calculated."}</p></div>}
      {review&&<><p className={styles.selected}>{review.title||sourceEndpoint(review.url)?.label}</p>{!review.previews.length&&<div className={styles.notice}><strong>No importable data table</strong><p>This page had no usable table with explicit, named column headers or literal CSV within the supported limits. Calendar and layout tables are excluded. Choose another source, read the original passages, or paste data.</p><div className={styles.sourceActions}><button disabled={!!busy||index===null} onClick={()=>index!==null&&void read(index)}>Read source evidence <ArrowRight size={14}/></button><Link href="/text">Paste a table <ArrowUpRight size={14}/></Link></div></div>}
      {review.previews.map(p=><article className={styles.tableCard} key={p.preview_id}><div className={styles.tableHead}><div><strong>{p.format} {p.table==="csv"?"":p.table}</strong><small>{p.n} rows · {p.columns.length} columns</small></div><button disabled={!!busy} onClick={()=>void importTable(p)}>{busy==="import"?"Preparing…":"Use this table"}<ArrowRight size={15}/></button></div><div className={styles.tableScroll}><table><thead><tr>{p.columns.map((c,i)=><th key={i}>{c}</th>)}</tr></thead><tbody>{p.sample.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v||"—"}</td>)}</tr>)}</tbody></table></div><p>Showing {p.sample.length} of {p.n} rows. Check that the columns, units and period match your question before using the table.</p></article>)}
      </>}
      {reading&&take&&<article className={styles.evidenceCard} aria-label="Evidence takeaway">
       <div className={styles.evidenceMeta}><span>{take.badge}</span>{sourceEndpoint(reading.url)&&<a href={reading.url} target="_blank" rel="noreferrer">{sourceEndpoint(reading.url)?.label} <ArrowUpRight size={14}/></a>}</div>
       <h3>{take.headline}</h3><p>{take.why}</p>
       <div className={styles.evidenceActions}>{requested?<a href="#comparison-lookup">Look up both sides <ArrowRight size={14}/></a>:<a href="#discovered-sources" onClick={e=>{const target=document.getElementById("discovered-sources");if(!target)return;e.preventDefault();target.focus({preventScroll:true});target.scrollIntoView({block:"start"});}}>Check another source <ArrowRight size={14}/></a>}</div>
       {!!take.quotes.length&&<details className={styles.originalQuotes}><summary>View original {take.quotes.length===1?"quote":"quotes"}</summary>
       {take.quotes.map((p,i)=><blockquote className={styles.passage} key={i}>{p.clipped?"…":""}{p.quote}{p.clipped?"…":""}{!!p.quantities.length&&<div className={styles.quantities}><span>Literal values</span>{p.quantities.map(v=><b key={v}>{v}</b>)}</div>}</blockquote>)}
       {reading.truncated&&<p>Only the returned excerpt was inspected.</p>}</details>}
      </article>}
    </section>
   </div>}
   {!!receipts.length&&<details className={styles.receipts}><summary>Monid execution receipts · free endpoints only</summary><ReceiptTrail receipts={receipts}/></details>}
   <details className={styles.advancedTools}><summary>Advanced tools</summary><div className={styles.footer}><Link href="/text">Paste your own table <ArrowUpRight size={14}/></Link><Link href="/">Back to catalogue <ArrowRight size={14}/></Link></div></details>
  </div>
 </main>;
}


function ComparisonLookup({initial,firstAnswer=false}:{initial:LookupInput;firstAnswer?:boolean}){
 const [input,setInput]=useState(initial),[checking,setChecking]=useState(false),[results,setResults]=useState<LookupResult[]|null>(null),[lookupReceipts,setLookupReceipts]=useState<Receipt[]>([]);
 const started=useRef(false),step=firstStep(input);
 function edit(next:LookupInput){setInput(next);setResults(null);setLookupReceipts([]);}
 async function run(next:LookupInput){
  if(checking||!lookupReady(next))return;
  setChecking(true);setResults(null);setLookupReceipts([]);
  try{setResults(await lookupComparison(next,{
   search:async q=>{const s=await call<SearchResult>("discover",{question:q,research:true},15000);setLookupReceipts(xs=>[...xs,s.receipt]);return s;},
   read:async (id,i)=>{const r=await call<ReadResult>("read",{search_id:id,index:i},15000);setLookupReceipts(xs=>[...xs,r.receipt]);return r;},
  }));}finally{setChecking(false);}
 }
 useEffect(()=>{
  if(!firstAnswer||started.current||!lookupReady(initial))return;
  started.current=true;void Promise.resolve().then(()=>run(initial));
  // Each new submitted question mounts a fresh comparison. Adjustments are explicit.
  // eslint-disable-next-line react-hooks/exhaustive-deps
 },[initial,firstAnswer]);
 const found=results?.filter(r=>r.state==="found").length??0;
 return <section className={firstAnswer?styles.firstAnswer:styles.lookup} id="comparison-lookup" aria-label="Comparison result">
  <h2>{input.subjects.join(" vs ")}</h2>
  {checking?<p role="status">Checking both sides…</p>:results?
   <><h3 role="status">{found===2?"Found evidence for both options":found===1?"Found evidence for one option":"Couldn’t find enough evidence to compare"}</h3>
    <p className={styles.answerNote}>{found===2?"Here’s what the sources say. These excerpts don’t establish an overall winner.":"We won’t guess. You can adjust the comparison and try again."}</p>
    <div className={styles.answerCards}>{results.map((r,i)=><article key={i}><h3>{r.subject}</h3>{r.quote?<p>{r.quote}</p>:<p>{r.state==="unavailable"?"Lookup unavailable.": "No comparable evidence found."}</p>}</article>)}</div>
    <details className={styles.receipts}><summary>Why this answer?</summary>
     {results.map((r,i)=>r.url&&<p key={i}><a href={r.url} target="_blank" rel="noreferrer">{r.subject}: source <ArrowUpRight size={13}/></a></p>)}
     {!!lookupReceipts.length&&<ReceiptTrail receipts={lookupReceipts}/>}
    </details></>:step==="goal"?
   <><h3>What matters to you?</h3><div className={styles.lookupChoices}>{([["price","Price"],["features","Features"]] as const).map(([goal,label])=><button key={goal} onClick={()=>{const next={...input,goal};edit(next);if(lookupReady(next))void run(next);}}>{label}</button>)}</div></>:step==="market"?
   <form className={styles.lookupForm} onSubmit={e=>{e.preventDefault();void run(input);}}><label>Which market should I check?<input value={input.market} onChange={e=>setInput({...input,market:e.target.value})} placeholder="Country or region" maxLength={60} required/></label><button disabled={!lookupReady(input)}>Check prices <ArrowRight size={14}/></button></form>:
   !firstAnswer?<button onClick={()=>void run(input)}>Find evidence for both <ArrowRight size={14}/></button>:null}
  <details className={styles.receipts}><summary>Adjust comparison</summary>
   <form className={styles.lookupForm} onSubmit={e=>{e.preventDefault();void run(input);}}>
    <fieldset disabled={checking}><legend className={styles.srOnly}>Comparison details</legend>
     {[0,1].map(i=><label key={i}>Option {i+1}<input value={input.subjects[i]} maxLength={90} onChange={e=>{const subjects:[string,string]=[...input.subjects];subjects[i]=e.target.value;edit({...input,subjects});}} required/></label>)}
     <label>Compare by<select value={input.goal} onChange={e=>edit({...input,goal:e.target.value as Goal})}><option value="">Choose a goal</option><option value="price">Price</option><option value="features">Features</option></select></label>
     {input.goal==="price"&&<label>Market<input value={input.market} maxLength={60} onChange={e=>edit({...input,market:e.target.value})}/></label>}
    </fieldset>
    <button disabled={checking||!lookupReady(input)}>Update comparison <ArrowRight size={14}/></button>
   </form>
  </details>
 </section>;
}
