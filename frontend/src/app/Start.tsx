"use client";
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, Search, Coffee, Table2, LoaderCircle, type LucideIcon} from "lucide-react";
import {Coins, CloudSun, Globe, Goal, FlaskConical} from "lucide-react";
import Brand from "./Brand";
import {requestedMeasure} from "./entry-routing";
import {catalogue, saveSourceSnapshot, type CatalogueEntry} from "@/lib/catalogue";
import AskPanel, {useAsk} from "./brain/AskPanel";
import {ThinkingMazeLive, emitThinking} from "@/components/thinking";
import styles from "./start.module.css";

const ENTRY_ICONS: Record<string, LucideIcon> = {
  "fx-frankfurter": Coins,
  "weather-open-meteo": CloudSun,
  "wikipedia-pageviews": Globe,
  "football-pl-2015-16": Goal,
};

function KindBadge({kind}:{kind:CatalogueEntry["kind"]}){
  return kind==="live"
    ? <span className={styles.badge + " " + styles.badgeLive}>Live</span>
    : <span className={styles.badge + " " + styles.badgePinned}>Snapshot</span>;
}

export default function Start({initial=""}:{initial?:string}) {
  const [question,setQuestion]=useState("");
  const [entries,setEntries]=useState<CatalogueEntry[]|null>(null);
  const [entriesError,setEntriesError]=useState("");
  const [proposalErr,setProposalErr]=useState("");
  const [fetching,setFetching]=useState(false);
  const flow=useAsk();
  const {run}=flow;
  const submitted=useRef("");
  useEffect(()=>{
    if(initial.length>=3 && submitted.current!==initial){
      submitted.current=initial;
      void run({question:initial});
    }
  },[initial,run]);
  const busy=fetching||flow.state.busy?"busy":"idle";
  const router=useRouter();
  const questionRef=useRef<HTMLTextAreaElement>(null);
  const pageRef=useRef<HTMLElement>(null);
  const active=Boolean(flow.state.question);
  useEffect(()=>{if(active)pageRef.current?.scrollTo({top:0,behavior:"instant"});},[active]);

  useEffect(()=>{
    catalogue.entries()
      .then(setEntries)
      .catch(e=>setEntriesError(e instanceof Error?e.message:"Catalogue unavailable."));
  },[]);

  const ask=question.trim();

  async function openEntry(entry:CatalogueEntry,next:Record<string,unknown>,q:string|null,why:string|null){
    setFetching(true);setProposalErr("");emitThinking({step:"fetch",status:"active"});
    try{
      const resp=await catalogue.fetch(entry.id,next,null,requestedMeasure(entry.id,q??""));
      const scope=typeof next.start==="string"&&typeof next.end==="string"?`Requested window: ${next.start} to ${next.end}${next.base&&next.quote?` · ${next.base}/${next.quote}`:next.place?` · ${next.place}`:next.article?` · ${next.article}`:""}.`:why;
      saveSourceSnapshot({
        origin:"catalogue",entry:resp.entry,question:q,why:scope,
        dataset_id:resp.dataset_id,session_id:resp.session_id,dataset_hash:resp.dataset_hash,
        source:resp.source,units:resp.units,profile:resp.profile,
        sufficiency:resp.sufficiency,analysis:resp.analysis,
        analysis_error:resp.analysis_error,meta:resp.meta,
      });
      emitThinking({step:resp.analysis?"compute":"check",status:"done"});
      router.push("/source?ds="+resp.dataset_id);
    }catch(e){
      setProposalErr(e instanceof Error?e.message:"Could not fetch that source.");
      setFetching(false);
    }
  }

  function submit(e:React.FormEvent){
    e.preventDefault();
    if(ask.length<3||flow.state.busy)return;
    setProposalErr("");
    setQuestion("");                      // the question now heads the investigation, so the box is free for the next one
    void flow.run({question:ask});
  }

  function tryExample(entry:CatalogueEntry){
    setProposalErr("");
    pageRef.current?.scrollTo({top:0,behavior:"smooth"});
    queueMicrotask(()=>questionRef.current?.focus());
    void flow.run({question:entry.example});
  }

  const monidHref="/discover?q="+encodeURIComponent(ask);

  return <main ref={pageRef} className={styles.page}>
   <a className="bp-skip" href="#start-content">Skip to questions</a>
   <header className={styles.header}><Brand/><nav><Link href="/lab">Analysis lab <ArrowUpRight size={14}/></Link></nav></header>
   <div className={styles.body + (active?" "+styles.activeBody:"")} id="start-content" tabIndex={-1}>
    <div className={styles.workspace + (active?" "+styles.activeWorkspace:"")}>
    <section className={styles.hero}>
     {active ? <><button type="button" className={styles.back} disabled={fetching} onClick={()=>{flow.reset();setQuestion("");setProposalErr("");}}>← Browse questions</button><h1>Ask a question.</h1></> : <><h1>Every answer has<br/>a <em>breaking point.</em></h1><p>Go beyond an answer. Move the cutoff, check the intervals, and see when your conclusion changes.</p></>}
     <form className={styles.search} onSubmit={submit}>
       <label htmlFor="start-question" className="sr-only">What do you want to compare?</label>
       <textarea ref={questionRef} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} id="start-question" name="question" autoComplete="off" required minLength={3} maxLength={400} rows={2} disabled={busy!=="idle"} placeholder={active?"Ask something else":"What do you want to find out? Or try an example below."} value={question} onChange={e=>{setQuestion(e.target.value);setProposalErr("")}}/>
       <div className={styles.formBottom}>
        <span className={styles.askHint}>Compare evidence, costs or your own data.</span>
        <div className={styles.submitActions}>{flow.state.busy&&<button type="button" className={styles.stop} onClick={()=>{setQuestion(flow.state.question);flow.stop();}}>Stop</button>}<button className={styles.submit} type="submit" disabled={ask.length<3||busy!=="idle"}>{flow.state.busy?<LoaderCircle className={styles.spin} size={16}/>:null}Investigate <ArrowRight size={17}/></button></div>
       </div>
     </form>
     {fetching&&<ThinkingMazeLive size="sm"/>}
     {proposalErr&&<p className={styles.errLine} role="alert">{proposalErr} {ask.length>=3&&<Link href={monidHref}>Search via Monid instead <ArrowUpRight size={12}/></Link>}</p>}
     <div className={styles.trust}><span>Evidence via Monid & public sources</span><span>Calculated, not guessed</span><span>OpenUI answer layouts</span></div>
    </section>

    {active&&<section className={styles.answerPane} aria-label="Investigation workspace"><AskPanel flow={{...flow,run:(r)=>{setQuestion("");return flow.run(r);}}}/></section>}
    </div>
    {!active&&<>
    <section className={styles.liveExamples} aria-label="Live evidence examples">
     <div className={styles.sectionHeader}><h2>Try a live investigation</h2><span>Free Monid search · review sources before calculating</span></div>
     <div className={styles.liveCards}>
       <Link href="/investigate?case=subscriptions"><span className={styles.cardIcon}><Coins size={19}/></span><div><strong>When should I switch to an annual plan?</strong><small>Compare real membership prices across durations.</small></div><ArrowRight size={17}/></Link>
       <Link href="/decision"><span className={styles.cardIcon}><Coffee size={19}/></span><div><strong>When does buying become cheaper?</strong><small>Find a product price and explore the break-even.</small></div><ArrowRight size={17}/></Link>
     </div>
    </section>
    <section className={styles.cases} aria-label="Catalogued sources">
     <div className={styles.sectionHeader}><h2>Sources in the catalogue</h2><span>Public datasets · ready to explore</span></div>
     {entriesError&&<p className={styles.errLine}>{entriesError} The live investigation options above still works normally.</p>}
     {!entries&&!entriesError&&<p className={styles.busyLine} role="status">Loading the catalogue…</p>}
     <div className={styles.cards}>{entries?.map(entry=>{
       const Icon=ENTRY_ICONS[entry.id]??Coins;
       return <div key={entry.id} className={styles.cardBox}>
        <div className={styles.cardTop}><span className={styles.cardIcon}><Icon size={19}/></span><KindBadge kind={entry.kind}/></div>
        <h3>{entry.name}</h3><p title={entry.description}>{entry.description}</p>
        <div className={styles.example}>“{entry.example}”</div>
        <div className={styles.entryActions}>
          <button className={styles.entryBtn} disabled={busy!=="idle"} onClick={()=>tryExample(entry)}><Search size={13}/> Ask this <ArrowRight size={13}/></button>
          {entry.params.length===0&&<button className={styles.entryBtn + " " + styles.entryBtnAlt} disabled={busy!=="idle"} onClick={()=>void openEntry(entry,{},null,null)}>{fetching?<LoaderCircle className={styles.spin} size={13}/>:null} Open <ArrowRight size={13}/></button>}
        </div>
       </div>;
     })}</div>
     <div className={styles.more}>
      <Link href="/text"><Table2 size={16}/> Bring your own table <ArrowUpRight size={13}/></Link>
      <Link href="/investigate?case=baseball"><Goal size={16}/> Saved baseball comparison <ArrowUpRight size={13}/></Link>
      <Link href="/demo"><FlaskConical size={16}/> Offline demo: 120 students, no network <ArrowUpRight size={13}/></Link>
    </div>
    </section>
    </>}
   </div>
  </main>;
}