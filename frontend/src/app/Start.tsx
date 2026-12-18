"use client";
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, Search, Coffee, Table2, LoaderCircle, type LucideIcon} from "lucide-react";
import {Coins, CloudSun, Globe, Goal, FlaskConical} from "lucide-react";
import Brand from "./Brand";
import {entryHref} from "./entry-routing";
import {
  catalogue, saveSourceSnapshot,
  type CatalogueEntry, type CatalogueProposal,
} from "@/lib/catalogue";
import styles from "./start.module.css";

const ENTRY_ICONS: Record<string, LucideIcon> = {
  "fx-frankfurter": Coins,
  "weather-open-meteo": CloudSun,
  "wikipedia-pageviews": Globe,
  "football-pl-2015-16": Goal,
};

function KindBadge({kind}:{kind:CatalogueEntry["kind"]}){
  return kind==="live"
    ? <span className={styles.badge + " " + styles.badgeLive}>live endpoint</span>
    : <span className={styles.badge + " " + styles.badgePinned}>pinned snapshot</span>;
}

function paramsFromDefaults(entry:CatalogueEntry):Record<string,string>{
  const out:Record<string,string>={};
  for(const f of entry.params) out[f.name]=f.default==null?"":String(f.default);
  return out;
}

/** Split string inputs into the typed payload the fetch endpoint expects. */
function collectParams(entry:CatalogueEntry, values:Record<string,string>):Record<string,unknown>{
  const out:Record<string,unknown>={};
  for(const f of entry.params){
    const raw=(values[f.name]??"").trim();
    if(raw===""){
      if(f.required) throw new Error(f.name+" is required for this source.");
      continue;
    }
    if(f.type.startsWith("number")){
      const v=Number(raw);
      if(!Number.isFinite(v)) throw new Error(f.name+" must be a number.");
      out[f.name]=v;
    }else out[f.name]=raw;
  }
  return out;
}

export default function Start() {
  const [mode,setMode]=useState<"comparison"|"ownership">("comparison");
  const [question,setQuestion]=useState("");
  const [entries,setEntries]=useState<CatalogueEntry[]|null>(null);
  const [entriesError,setEntriesError]=useState("");
  const [proposal,setProposal]=useState<CatalogueProposal|null>(null);
  const [proposalErr,setProposalErr]=useState("");
  const [paramErr,setParamErr]=useState("");
  const [params,setParams]=useState<Record<string,string>>({});
  const [busy,setBusy]=useState<"idle"|"suggest"|"fetch">("idle");
  const router=useRouter();
  const questionRef=useRef<HTMLTextAreaElement>(null);
  const panelRef=useRef<HTMLDivElement>(null);

  useEffect(()=>{
    catalogue.entries()
      .then(setEntries)
      .catch(e=>setEntriesError(e instanceof Error?e.message:"Catalogue unavailable."));
  },[]);

  const proposalEntry=proposal?.entry_id?entries?.find(e=>e.id===proposal.entry_id)??null:null;
  const ask=question.trim();

  async function openEntry(entry:CatalogueEntry,next:Record<string,unknown>,q:string|null,why:string|null){
    setBusy("fetch");setProposalErr("");setParamErr("");
    try{
      const resp=await catalogue.fetch(entry.id,next,null);
      saveSourceSnapshot({
        origin:"catalogue",entry:resp.entry,question:q,why,
        dataset_id:resp.dataset_id,session_id:resp.session_id,dataset_hash:resp.dataset_hash,
        source:resp.source,units:resp.units,profile:resp.profile,
        sufficiency:resp.sufficiency,analysis:resp.analysis,
        analysis_error:resp.analysis_error,meta:resp.meta,
      });
      router.push("/source?ds="+resp.dataset_id);
    }catch(e){
      setProposalErr(e instanceof Error?e.message:"Could not fetch that source.");
      setBusy("idle");
    }
  }

  async function askQuestion(q:string){
    setProposal(null);setProposalErr("");setParamErr("");
    setBusy("suggest");
    try{
      const res=await catalogue.suggest(q);
      setEntries(current=>current??res.entries);
      setProposal(res.proposal);
      const entry=res.entries.find(e=>e.id===res.proposal.entry_id)??null;
      if(res.proposal.matched!=="none"&&entry){
        const base=paramsFromDefaults(entry);
        for(const [k,v] of Object.entries(res.proposal.params)){
          if(v!=null&&base[k]!=="") base[k]=String(v);
        }
        setParams(base);
      }
    }catch(e){
      setProposal(null);
      setProposalErr(e instanceof Error?e.message:"Could not check the catalogue.");
    }finally{setBusy("idle")}
  }

  function submit(e:React.FormEvent){
    e.preventDefault();
    if(ask.length<3)return;
    if(mode==="ownership"){router.push(entryHref(mode,ask));return;}
    void askQuestion(ask);
  }

  function tryExample(entry:CatalogueEntry){
    setMode("comparison");
    setQuestion(entry.example);
    setProposal(null);setProposalErr("");
    window.scrollTo({top:0,behavior:"smooth"});
    queueMicrotask(()=>questionRef.current?.focus());
    void askQuestion(entry.example);
  }

  function submitProposal(){
    if(!proposalEntry||!proposal)return;
    try{
      const next=collectParams(proposalEntry,params);
      void openEntry(proposalEntry,next,ask||proposalEntry.example,proposal.why||null);
    }catch(e){
      setParamErr(e instanceof Error?e.message:"");
    }
  }

  const monidHref=entryHref("comparison",ask);
  const fallbackIsText=proposal?.fallback==="text";

  return <main className={styles.page}>
   <a className="bp-skip" href="#start-content">Skip to questions</a>
   <header className={styles.header}><Brand/><nav><Link href="/investigate">Investigations</Link><Link href="/lab">Analysis lab <ArrowUpRight size={14}/></Link></nav></header>
   <div className={styles.body} id="start-content" tabIndex={-1}>
    <section className={styles.hero}>
     <h1>Every answer has<br/>a <em>breaking point.</em></h1>
     <p>Go beyond an answer. Move the cutoff, check the intervals, and find the exact point where your conclusion changes.</p>
     <form className={styles.search} onSubmit={submit}>
       <label htmlFor="start-question" className="sr-only">{mode==="comparison"?"What do you want to compare?":"What are you considering buying?"}</label>
       <textarea ref={questionRef} id="start-question" name="question" autoComplete="off" required minLength={3} maxLength={mode==="ownership"?200:400} rows={2} placeholder={mode==="comparison"?"What do you want to compare? Or try a source below.":"What are you considering buying?"} value={question} onChange={e=>{setQuestion(e.target.value);setProposalErr("")}}/>
       <div className={styles.formBottom}>
        <div className={styles.mode} role="group" aria-label="Question type"><button type="button" aria-pressed={mode==="comparison"} onClick={()=>{setMode("comparison");setProposal(null);setProposalErr("")}}><Search size={15}/> Compare</button><button type="button" aria-pressed={mode==="ownership"} onClick={()=>{setMode("ownership");setProposal(null);setProposalErr("")}}><Coffee size={15}/> Buy vs pay per use</button></div>
        <button className={styles.submit} type="submit" disabled={ask.length<3||busy!=="idle"}>{busy==="suggest"?<LoaderCircle className={styles.spin} size={16}/>:null}{mode==="comparison"?"Check the sources":"Investigate"} <ArrowRight size={17}/></button>
       </div>
     </form>
     {busy!=="idle"&&<p className={styles.busyLine} role="status">{busy==="suggest"?"Checking the catalogue for a source…":"Fetching the data…"}</p>}
     {proposalErr&&<p className={styles.errLine} role="alert">{proposalErr}</p>}
     <div className={styles.trust}><span>Free, no-key sources first · Monid behind them</span><span>Every grid point computed by the server</span><span>Generative interfaces by OpenUI</span></div>
    </section>

    {mode==="comparison"&&proposal&&<section className={styles.proposal} ref={panelRef} aria-label="Source proposal">
     {proposalEntry?(<>
      <div className={styles.propHead}><span className={styles.propEyebrow}>A catalogued source answers this</span><KindBadge kind={proposalEntry.kind}/></div>
      <h2>{proposalEntry.name}</h2>
      {proposal.why&&<p className={styles.propWhy}>{proposal.why}</p>}
      {proposalEntry.params.length>0?(<>
        <div className={styles.paramGrid}>
          {proposalEntry.params.map(f=>{
            const inputType=f.type.startsWith("date")?"date":f.type.startsWith("number")?"number":"text";
            return <label key={f.name} className={styles.paramField}>
              <span>{f.name}{f.required?"":" · optional"}</span>
              <input type={inputType} value={params[f.name]??""} onChange={e=>{setParams(p=>({...p,[f.name]:e.target.value}));setParamErr("")}} placeholder={f.default==null?"":String(f.default)} disabled={busy==="fetch"}/>
            </label>;
          })}
        </div>
        {paramErr&&<p className={styles.errLine} role="alert">{paramErr}</p>}
      </>):null}
      <div className={styles.ctaRow}>
        <button className={styles.ctaPrimary} disabled={busy!=="idle"} onClick={submitProposal}>{busy==="fetch"?<LoaderCircle className={styles.spin} size={15}/>:null} Fetch the data <ArrowRight size={15}/></button>
        <button className={styles.ctaGhost} disabled={busy!=="idle"} onClick={()=>{setProposal(null);setParamErr("")}}>Start over</button>
      </div>
     </>):(<>
      <div className={styles.propHead}><span className={styles.propEyebrow}>No catalogued source covers this</span></div>
      <h2>Two honest ways in</h2>
      <p className={styles.propWhy}>{proposal.matched==="none"&&proposal.why?proposal.why+" ":""}Nothing in the catalogue answers it with one fetch — so here are the other doors.</p>
      <div className={styles.ctaRow}>
        {fallbackIsText?<>
          <Link className={styles.ctaPrimary} href="/text"><Table2 size={15}/> Paste your own data <ArrowRight size={15}/></Link>
          <Link className={styles.ctaSecondary} href={monidHref}>Search the web via Monid <ArrowUpRight size={14}/></Link>
        </>:<>
          <Link className={styles.ctaPrimary} href={monidHref}><Search size={15}/> Search the web via Monid <ArrowRight size={15}/></Link>
          <Link className={styles.ctaSecondary} href="/text">I have the numbers — paste them <ArrowUpRight size={14}/></Link>
        </>}
      </div>
     </>)}
    </section>}

    <section className={styles.cases} aria-label="Catalogued sources">
     <div className={styles.sectionHeader}><h2>Sources in the catalogue</h2><span>Free, no key needed · live endpoints and one pinned snapshot</span></div>
     {entriesError&&<p className={styles.errLine}>{entriesError} The Monid workspace below still works normally.</p>}
     {!entries&&!entriesError&&<p className={styles.busyLine} role="status">Loading the catalogue…</p>}
     <div className={styles.cards}>{entries?.map(entry=>{
       const Icon=ENTRY_ICONS[entry.id]??Coins;
       return <div key={entry.id} className={styles.cardBox}>
        <div className={styles.cardTop}><span className={styles.cardIcon}><Icon size={19}/></span><KindBadge kind={entry.kind}/></div>
        <h3>{entry.name}</h3><p>{entry.description}</p>
        <div className={styles.example}>“{entry.example}”</div>
        <div className={styles.entryActions}>
          <button className={styles.entryBtn} disabled={busy!=="idle"} onClick={()=>tryExample(entry)}><Search size={13}/> Ask this <ArrowRight size={13}/></button>
          {entry.params.length===0&&<button className={styles.entryBtn + " " + styles.entryBtnAlt} disabled={busy!=="idle"} onClick={()=>void openEntry(entry,{},null,null)}>{busy==="fetch"?<LoaderCircle className={styles.spin} size={13}/>:null} Open <ArrowRight size={13}/></button>}
        </div>
       </div>;
     })}</div>
     <div className={styles.more}>
      <Link href="/text"><Table2 size={16}/> Bring your own table <ArrowUpRight size={13}/></Link>
      <Link href="/investigate?case=subscriptions"><Coins size={16}/> Subscription pricing <ArrowUpRight size={13}/></Link>
      <Link href="/investigate?case=baseball"><Goal size={16}/> Saved baseball comparison <ArrowUpRight size={13}/></Link>
      <Link href="/demo"><FlaskConical size={16}/> Offline demo: 120 students, no network <ArrowUpRight size={13}/></Link>
    </div>
    </section>
   </div>
  </main>;
}