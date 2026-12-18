"use client";
import {useState} from "react";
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
type SearchResult={status:"sources";search_id:string;question:string;sources:Source[];receipt:Receipt};
type ScopeResult={status:"needs_measurement";question:string;message:string};
type Preview={preview_id:string;columns:string[];sample:string[][];n:number;table:string;format:string;url:string};
type PreviewResult={previews:Preview[];receipt:Receipt;title?:string;url:string};
type Imported=Omit<SourceSnapshot,"origin"|"why">;
async function call<T>(path:string,data:unknown):Promise<T>{
 const response=await fetch(`${API_BASE_URL}/evidence/${path}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal:AbortSignal.timeout(125000)});
 const result=await response.json().catch(()=>null);
 if(!response.ok||!result)throw Error(typeof result?.detail==="string"?result.detail:`Request failed (${response.status})`);
 return result;
}
export default function DiscoveryPage({initial}:{initial:string}){
 const router=useRouter();
 const [question,setQuestion]=useState(initial),[search,setSearch]=useState<SearchResult|null>(null),[review,setReview]=useState<PreviewResult|null>(null),[receipts,setReceipts]=useState<Receipt[]>([]),[index,setIndex]=useState<number|null>(null),[busy,setBusy]=useState<"search"|"preview"|"import"|null>(null),[error,setError]=useState(""),[scope,setScope]=useState<ScopeResult|null>(null);
 async function find(e:React.FormEvent){e.preventDefault();if(question.trim().length<3)return;setSearch(null);setReview(null);setIndex(null);setReceipts([]);setError("");setScope(null);setBusy("search");try{const result=await call<SearchResult|ScopeResult>("discover",{question:question.trim()});if(result.status==="needs_measurement"){setScope(result);return;}setSearch(result);setReceipts([result.receipt]);}catch(e){setError(e instanceof Error?e.message:"Search unavailable");}finally{setBusy(null);}}
 async function inspect(i:number){if(!search)return;setIndex(i);setReview(null);setError("");setBusy("preview");try{const result=await call<PreviewResult>("preview",{search_id:search.search_id,index:i});setReview(result);setReceipts(r=>[...r,result.receipt]);}catch(e){setError(e instanceof Error?e.message:"Source unavailable");}finally{setBusy(null);}}
 async function importTable(preview:Preview){setError("");setBusy("import");try{const result=await call<Imported>("import",{preview_id:preview.preview_id});saveSourceSnapshot({...result,origin:"monid",why:"Source table selected by you. The answer is limited to the observations present in this dataset."});router.push("/source?ds="+result.dataset_id);}catch(e){setError(e instanceof Error?e.message:"Could not import this table");setBusy(null);}}
 return <main className={styles.page}>
  <header className={styles.header}><Brand/><Link href="/">New question <ArrowRight size={15}/></Link></header>
  <div className={styles.workspace}>
   <div className={styles.intro}><span><Database size={16}/> Evidence discovery</span><h1>Find the data behind your question.</h1><p>Search public sources with Monid, inspect the actual observations, then choose what to analyse.</p></div>
   <form className={styles.search} onSubmit={find}><label htmlFor="discovery-question">Question</label><textarea id="discovery-question" rows={2} maxLength={400} value={question} disabled={!!busy} onChange={e=>{setQuestion(e.target.value);setSearch(null);setReview(null);setIndex(null);setReceipts([]);setError("");setScope(null)}}/><button disabled={!!busy||question.trim().length<3}>{busy==="search"?<LoaderCircle className={styles.spin} size={17}/>:<Search size={17}/>} Find sources</button></form>
   {scope?<section className={styles.scope} role="status"><h2>A question that needs a different approach</h2><p>{scope.message}</p><p>No sources were fetched and no calculation was run.</p><div className={styles.scopeExamples}><span>Try a measurable question:</span>{["How has global temperature changed over time?","How do LeBron and Wembanyama compare in points per game?"].map(q=><button key={q} onClick={()=>{setQuestion(q);setScope(null);}}>{q} <ArrowRight size={14}/></button>)}</div></section>:<Trace steps={[{label:"Discover sources",state:busy==="search"?"active":search?"done":"pending",description:search?`${search.sources.length} results`:undefined},{label:"Inspect source",state:busy==="preview"?"active":review?"done":search?"review":"pending"},{label:"Choose data",state:busy==="import"?"active":review?.previews.length?"review":"pending"},{label:"Calculate answer",state:"pending"}]}/>}
   {error&&<div role="alert" className={styles.notice}><strong>Could not complete this step</strong><p>{error}</p><Link href="/text">Bring your own data <ArrowUpRight size={13}/></Link></div>}
   {search&&<div className={styles.columns}>
    <section className={styles.results} aria-label="Discovered sources"><h2>Sources <small>{search.sources.length}</small></h2><p>Choose one to inspect. Search results are not verified datasets.</p>
     {!search.sources.length&&<div className={styles.notice}>No public sources found. Try a more specific question or <Link href="/text">paste a table</Link>.</div>}
     {search.sources.map((src,i)=>{const url=sourceEndpoint(src.url);return <article className={styles.result} data-selected={index===i} key={src.url}>
       <div className={styles.resultTitle}><span>{url?.label??"Public source"}</span>{url&&<a aria-label="Open original source" href={url.href} target="_blank" rel="noreferrer"><ArrowUpRight size={15}/></a>}</div>
       <h3>{src.title||url?.label||"Source"}</h3>{src.snippet&&<p>{src.snippet}</p>}
       <button disabled={!!busy} onClick={()=>void inspect(i)}>{busy==="preview"&&index===i?<LoaderCircle size={15} className={styles.spin}/>:<ScanLine size={15}/>} {index===i&&review?"Inspect again":"Inspect data"}</button>
     </article>})}
    </section>
    <section className={styles.review} aria-label="Source table review"><h2>Review observations</h2>
      {!review&&<div className={styles.empty}><Table2 size={24}/><strong>{busy==="preview"?"Reading selected source…":"Select a source"}</strong><p>{busy==="preview"?"Monid checks the free fetch tool before retrieving the page.":"The actual extracted headers and rows will appear here before anything is calculated."}</p></div>}
      {review&&<><p className={styles.selected}>{review.title||sourceEndpoint(review.url)?.label}</p>{!review.previews.length&&<div className={styles.notice}><strong>No importable data table</strong><p>This page had no usable table with explicit, named column headers or literal CSV within the supported limits. Calendar and layout tables are excluded. Choose another source or paste the data.</p><Link href="/text">Paste a table <ArrowUpRight size={14}/></Link></div>}
      {review.previews.map(p=><article className={styles.tableCard} key={p.preview_id}><div className={styles.tableHead}><div><strong>{p.format} {p.table==="csv"?"":p.table}</strong><small>{p.n} rows · {p.columns.length} columns</small></div><button disabled={!!busy} onClick={()=>void importTable(p)}>{busy==="import"?"Preparing…":"Use this table"}<ArrowRight size={15}/></button></div><div className={styles.tableScroll}><table><thead><tr>{p.columns.map((c,i)=><th key={i}>{c}</th>)}</tr></thead><tbody>{p.sample.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v||"—"}</td>)}</tr>)}</tbody></table></div><p>Showing {p.sample.length} of {p.n} rows. Check that the columns, units and period match your question before using the table.</p></article>)}
      </>}
    </section>
   </div>}
   {!!receipts.length&&<details className={styles.receipts}><summary>Monid execution receipts · free endpoints only</summary><ReceiptTrail receipts={receipts}/></details>}
   <div className={styles.footer}><Link href="/text">Bring your own data <ArrowUpRight size={14}/></Link><Link href="/">Back to catalogue <ArrowRight size={14}/></Link></div>
  </div>
 </main>;
}
