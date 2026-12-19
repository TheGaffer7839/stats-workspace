"use client";
import {useEffect,useRef,useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight,ArrowUpRight,Database,Search,Table2,ScanLine,LoaderCircle} from "lucide-react";
import Brand from "../Brand";
import Trace from "../Trace";
import {ReceiptTrail,type Receipt} from "../EvidenceInstruments";
import {API_BASE_URL} from "@/lib/api";
import {saveSourceSnapshot,sourceEndpoint,type SourceSnapshot} from "@/lib/catalogue";
import styles from "./discovery.module.css";

type Source={url:string;title?:string;snippet?:string};
type SearchResult={status:"sources";research:boolean;search_id:string;question:string;sources:Source[];receipt:Receipt};
type ScopeResult={status:"needs_measurement";question:string;message:string};
type Preview={preview_id:string;columns:string[];sample:string[][];n:number;table:string;format:string;url:string};
type PreviewResult={previews:Preview[];receipt:Receipt;title?:string;url:string};
type ReadResult={url:string;title?:string;passages:{quote:string;clipped:boolean;quantities:string[]}[];truncated:boolean;receipt:Receipt};
type Imported=Omit<SourceSnapshot,"origin"|"why">;
async function call<T>(path:string,data:unknown,signal:AbortSignal):Promise<T>{
 const response=await fetch(`${API_BASE_URL}/evidence/${path}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal:AbortSignal.any([signal,AbortSignal.timeout(45000)])});
 const result=await response.json().catch(()=>null);
 if(!response.ok||!result)throw Error(typeof result?.detail==="string"?result.detail:`Request failed (${response.status})`);
 return result;
}
export default function DiscoveryPage({initial}:{initial:string}){
 const router=useRouter();
 const [question,setQuestion]=useState(initial),[search,setSearch]=useState<SearchResult|null>(null),[review,setReview]=useState<PreviewResult|null>(null),[reading,setReading]=useState<ReadResult|null>(null),[receipts,setReceipts]=useState<Receipt[]>([]),[index,setIndex]=useState<number|null>(null),[busy,setBusy]=useState<"search"|"preview"|"read"|"import"|null>(null),[error,setError]=useState(""),[scope,setScope]=useState<ScopeResult|null>(null);
 const current=useRef<AbortController|null>(null);
 useEffect(()=>()=>{current.current?.abort();current.current=null;},[]);
 type Task=NonNullable<typeof busy>;
 async function perform<T>(task:Task,path:string,data:unknown,accept:(result:T)=>void){
   current.current?.abort();
   const controller=new AbortController();current.current=controller;
   setError("");setBusy(task);
   try{
     const result=await call<T>(path,data,controller.signal);
     if(current.current===controller&&!controller.signal.aborted)accept(result);
   }catch(e){
     if(current.current===controller&&!controller.signal.aborted)setError(e instanceof Error&&e.name==="TimeoutError"?"This source took more than 45 seconds. Try another source or a narrower query.":e instanceof Error?e.message:"Source unavailable");
   }finally{if(current.current===controller){current.current=null;setBusy(null);}}
 }
 function stop(){current.current?.abort();current.current=null;setBusy(null);setError("Stopped waiting. Choose another source or search again.");}
 async function find(research=false){
   if(question.trim().length<3)return;
   setSearch(null);setReview(null);setReading(null);setIndex(null);setReceipts([]);setScope(null);
   await perform<SearchResult|ScopeResult>("search","discover",{question:question.trim(),research},result=>{
     if(result.status==="needs_measurement"){setScope(result);return;}
     setSearch(result);setReceipts([result.receipt]);
   });
 }
 async function inspect(i:number){if(!search)return;setIndex(i);setReview(null);setReading(null);await perform<PreviewResult>("preview","preview",{search_id:search.search_id,index:i},result=>{setReview(result);setReceipts(r=>[...r,result.receipt]);});}
 async function read(i:number){if(!search)return;setIndex(i);setReview(null);setReading(null);await perform<ReadResult>("read","read",{search_id:search.search_id,index:i},result=>{setReading(result);setReceipts(r=>[...r,result.receipt]);});}
 async function importTable(preview:Preview){await perform<Imported>("import","import",{preview_id:preview.preview_id},result=>{saveSourceSnapshot({...result,origin:"monid",why:"Source table selected by you. The answer is limited to the observations present in this dataset."});router.push("/source?ds="+result.dataset_id);});}
 return <main className={styles.page}>
  <header className={styles.header}><Brand/><Link href="/">New question <ArrowRight size={15}/></Link></header>
  <div className={styles.workspace}>
   <div className={styles.intro}><span><Database size={16}/> Evidence discovery</span><h1>Find evidence</h1><p>Explore public sources from Monid. Read passages or choose a dataset to analyse.</p></div>
   <form className={styles.search} onSubmit={e=>{e.preventDefault();void find();}}><label htmlFor="discovery-question">Question</label><textarea id="discovery-question" onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} rows={2} maxLength={400} value={question} disabled={!!busy} onChange={e=>{setQuestion(e.target.value);setSearch(null);setReview(null);setReading(null);setIndex(null);setReceipts([]);setError("");setScope(null)}}/><button disabled={!!busy||question.trim().length<3}>{busy==="search"?<LoaderCircle className={styles.spin} size={17}/>:<Search size={17}/>} Find sources</button></form>
   {busy&&<div className={styles.activity} role="status"><LoaderCircle size={16} className={styles.spin}/><span>{{search:"Searching public sources",preview:"Looking for usable tables",read:"Reading the source",import:"Preparing the analysis"}[busy]}</span><button type="button" onClick={stop}>Stop waiting</button></div>}
   {scope?<section className={styles.scope} role="status"><h2>A question that needs a different approach</h2><p>{scope.message}</p><p>No sources were fetched and no calculation was run.</p><button onClick={()=>void find(true)}>Research this question <ArrowRight size={14}/></button><div className={styles.scopeExamples}><span>Try a measurable question:</span>{["How has global temperature changed over time?","How do LeBron and Wembanyama compare in points per game?"].map(q=><button key={q} onClick={()=>{setQuestion(q);setScope(null);}}>{q} <ArrowRight size={14}/></button>)}</div></section>:<Trace steps={[{label:"Find sources",state:busy==="search"?"active":search?"done":"pending",description:search?`${search.sources.length} results`:undefined},{label:"Inspect source",state:busy==="preview"||busy==="read"?"active":review||reading?"done":search?"review":"pending",description:search&&!review&&!reading&&!busy?"Choose a source":undefined},{label:"Use evidence",state:busy==="import"?"active":reading?"done":review?.previews.length?"review":review?"skipped":"pending",description:reading?"Passages ready · no calculation":review?.previews.length?"Select a table to open analysis":review?"No usable table":undefined}]}/>}
   {error&&<div role="alert" className={styles.notice}><strong>Could not complete this step</strong><p>{error}</p><Link href="/text">Bring your own data <ArrowUpRight size={13}/></Link></div>}
   {search&&<div className={styles.columns}>
    <section className={styles.results} aria-label="Discovered sources"><h2>Sources <small>{search.sources.length}</small></h2><p>{search.research?"Read the original source passages.":"Search results are not verified datasets. Select a source to inspect."}</p>
     {!search.sources.length&&<div className={styles.notice}>No public sources found. Try a more specific question or <Link href="/text">paste a table</Link>.</div>}
     {search.sources.map((src,i)=>{const url=sourceEndpoint(src.url);return <article className={styles.result} data-selected={index===i} key={src.url}>
       <div className={styles.resultTitle}><span>{url?.label??"Public source"}</span>{url&&<a aria-label="Open original source" href={url.href} target="_blank" rel="noreferrer"><ArrowUpRight size={15}/></a>}</div>
       <h3>{src.title||url?.label||"Source"}</h3>{src.snippet&&<p>{src.snippet}</p>}
       <div className={styles.sourceActions}>{!search.research&&<button disabled={!!busy} onClick={()=>void inspect(i)}>{busy==="preview"&&index===i?<LoaderCircle size={15} className={styles.spin}/>:<ScanLine size={15}/>} {index===i&&review?"Inspect again":"Find tables"}</button>}<button disabled={!!busy} onClick={()=>void read(i)}>{busy==="read"&&index===i?<LoaderCircle size={15} className={styles.spin}/>:<ArrowUpRight size={15}/>} Read source</button></div>
     </article>})}
    </section>
    <section className={styles.review} aria-label="Source table review" aria-busy={busy==="preview"||busy==="read"||busy==="import"}><h2>{reading||search.research?"Source evidence":"Review observations"}</h2>
      {!review&&!reading&&<div className={styles.empty}><Table2 size={24}/><strong>{busy==="preview"||busy==="read"?"Reading selected source…":"Select a source"}</strong><p>{busy==="preview"||busy==="read"?"Monid checks the free fetch tool before retrieving the page.":search.research?"Relevant excerpts from the selected page will appear here.":"The actual extracted headers and rows will appear here before anything is calculated."}</p></div>}
      {review&&<><p className={styles.selected}>{review.title||sourceEndpoint(review.url)?.label}</p>{!review.previews.length&&<div className={styles.notice}><strong>No importable data table</strong><p>No structured observations were found. Read the original passages or select another source. No calculation is running.</p><div className={styles.sourceActions}><button disabled={!!busy||index===null} onClick={()=>index!==null&&void read(index)}>Read source evidence <ArrowRight size={14}/></button><Link href="/text">Paste a table <ArrowUpRight size={14}/></Link></div></div>}
      {review.previews.map(p=><article className={styles.tableCard} key={p.preview_id}><div className={styles.tableHead}><div><strong>{p.format} {p.table==="csv"?"":p.table}</strong><small>{p.n} rows · {p.columns.length} columns</small></div><button disabled={!!busy} onClick={()=>void importTable(p)}>{busy==="import"?"Preparing…":"Analyse table"}<ArrowRight size={15}/></button></div><div className={styles.tableScroll}><table><thead><tr>{p.columns.map((c,i)=><th key={i}>{c}</th>)}</tr></thead><tbody>{p.sample.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v||"—"}</td>)}</tr>)}</tbody></table></div><p>Showing {p.sample.length} of {p.n} rows. Check that the columns, units and period match your question before using the table.</p></article>)}
      </>}
      {reading&&<article className={styles.tableCard}><div className={styles.tableHead}><div><strong>{reading.title||sourceEndpoint(reading.url)?.label||"Selected source"}</strong><small>Literal excerpts · not verified conclusions</small></div>{sourceEndpoint(reading.url)&&<a href={reading.url} target="_blank" rel="noreferrer">Original source <ArrowUpRight size={14}/></a>}</div>
      {reading.passages.length?reading.passages.map((p,i)=><blockquote className={styles.passage} key={i}>{p.clipped?"…":""}{p.quote}{p.clipped?"…":""}{!!p.quantities.length&&<div className={styles.quantities}><span>Literal values</span>{p.quantities.map(v=><b key={v}>{v}</b>)}</div>}</blockquote>):<div className={styles.notice}>No matching readable passages were returned. Try another source.</div>}
      <div className={styles.readComplete}><strong>Source review complete</strong><span>These are excerpts, not a calculated answer. No further step is running.</span><Link href={"/?q="+encodeURIComponent(search.question)}>Start a new automatic search <ArrowRight size={14}/></Link></div>
      <p>{reading.truncated?"Only the returned excerpt of this page was inspected. ":""}Excerpts are selected by keyword overlap. They may be incomplete or contradictory; they are not a generated answer and no numbers were inferred.</p></article>}
    </section>
   </div>}
   {!!receipts.length&&<details className={styles.receipts}><summary>Monid execution receipts · free endpoints only</summary><ReceiptTrail receipts={receipts}/></details>}
   <div className={styles.footer}><Link href="/text">Bring your own data <ArrowUpRight size={14}/></Link><Link href="/">Back to catalogue <ArrowRight size={14}/></Link></div>
  </div>
 </main>;
}
