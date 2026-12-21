"use client";
import ShapeGrid from "./grid/ShapeGrid";
import StrokeText from "./stroke/StrokeText";
import HeroTicker from "./live/HeroTicker";
import DigConsole from "./brain/DigConsole";
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {ArrowRight, ArrowUpRight, Table2, LoaderCircle} from "lucide-react";
import {Goal, FlaskConical} from "lucide-react";
import Brand from "./Brand";
import AskPanel, {useAsk} from "./brain/AskPanel";
import ClaimStrip from "./claims/ClaimStrip";
import LiveInvestigation from "./live/LiveInvestigation";
import styles from "./start.module.css";

export default function Start({initial=""}:{initial?:string}) {
  const [question,setQuestion]=useState("");
  const [proposalErr,setProposalErr]=useState("");
  const flow=useAsk();
  const {run}=flow;
  const submitted=useRef("");
  useEffect(()=>{
    if(initial.length>=3 && submitted.current!==initial){
      submitted.current=initial;
      void run({question:initial});
    }
  },[initial,run]);
  const busy=flow.state.busy?"busy":"idle";
  const questionRef=useRef<HTMLTextAreaElement>(null);
  const pageRef=useRef<HTMLElement>(null);
  const active=Boolean(flow.state.question);
  useEffect(()=>{if(active)pageRef.current?.scrollTo({top:0,behavior:"instant"});},[active]);

  const ask=question.trim();

  function submit(e:React.FormEvent){
    e.preventDefault();
    if(ask.length<3||flow.state.busy)return;
    setProposalErr("");
    setQuestion("");                      // the question now heads the investigation, so the box is free for the next one
    void flow.run({question:ask});
  }

  function askClaim(claim:string){
    if(flow.state.busy)return;
    setProposalErr("");
    void flow.run({question:claim});
  }

  const monidHref="/discover?q="+encodeURIComponent(ask);

  return <main ref={pageRef} className={styles.page}>
   {!active && <div aria-hidden="true" className={styles.grid}>
     <ShapeGrid cellSize={54} opacity={.56} direction="none" lineColor="rgba(103,145,202,.12)"
       hoverColor="#538ee8" fillOpacity={.12} radius={1.25} trail={.32}
       glow={0} fade={0} clickCascade={false} intro={false} dpr={1}/>
   </div>}
   <a className="bp-skip" href="#start-content">Skip to questions</a>
   <header className={styles.header}><Brand/><nav><span className={styles.labTip}><Link href="/lab" aria-describedby="lab-tip">Analysis lab <ArrowUpRight size={14}/></Link><span id="lab-tip" role="tooltip" className={styles.tip}><b>Breakpoint for your own data.</b> Upload a CSV and run statistical tests on it. Opens in a separate workspace.</span></span></nav></header>
   <div className={styles.body + (active?" "+styles.activeBody:"")} id="start-content" tabIndex={-1}>
    <div className={styles.workspace + (active?" "+styles.activeWorkspace:"")}>
    <section className={styles.hero + (active?" "+styles.chatBox:"")}>
     {active ? <>
       <div className={styles.paneHeader}>
         <button type="button" className={styles.back} onClick={()=>{flow.reset();setQuestion("");setProposalErr("");}}>← Browse questions</button>
         <span className={styles.paneTag}>Chat</span>
       </div>
       <div className={styles.chatThread} aria-label="Asked questions">
         {flow.past.slice().reverse().map(p => <button key={p.question} type="button" className={styles.pastBubble} disabled={flow.state.busy} onClick={()=>{setQuestion("");void flow.run({question:p.question});}}>
           <small>Earlier</small><span>{p.question}</span>
         </button>)}
         <div className={styles.activeBubble}><small>Current question</small><p>{flow.state.question}</p></div>
       </div>
       <DigConsole state={flow.state}/>
     </> : <><h1>Every answer has <br/>a <StrokeText text="breaking point." /></h1><p>Go beyond an answer. Move the cutoff, check the intervals, and see when your conclusion changes.</p></>}
     <form className={styles.search} onSubmit={submit}>
       <label htmlFor="start-question" className="sr-only">What do you want to compare?</label>
       <textarea ref={questionRef} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} id="start-question" name="question" autoComplete="off" required minLength={3} maxLength={400} rows={2} disabled={busy!=="idle"} placeholder={active?"Ask a follow-up or a new question…":"What do you want to find out? Or try an example below."} value={question} onChange={e=>{setQuestion(e.target.value);setProposalErr("")}}/>
       <div className={styles.formBottom}>
        <span className={styles.askHint}>{active?"Enter to send":"Compare evidence, costs or your own data."}</span>
        <div className={styles.submitActions}>
          {flow.state.busy&&<button type="button" className={styles.stop} onClick={()=>{setQuestion(flow.state.question);flow.stop();}}>Stop</button>}
          <button className={styles.submit} type="submit" data-busy={flow.state.busy?"yes":undefined} disabled={!flow.state.busy && ask.length<3} aria-busy={flow.state.busy}>
            {flow.state.busy?<><LoaderCircle className={styles.spin} size={15}/> Investigating…</>:<>Investigate <ArrowRight size={16}/></>}
          </button>
        </div>
       </div>
     </form>
     {proposalErr&&<p className={styles.errLine} role="alert">{proposalErr} {ask.length>=3&&<Link href={monidHref}>Search via Monid instead <ArrowUpRight size={12}/></Link>}</p>}
     {!active&&<div className={styles.trust}><span>Evidence via Monid & public sources</span><span>Calculated, not guessed</span><span>OpenUI answer layouts</span></div>}
    </section>

    {active&&<section className={styles.answerPane + " " + styles.responseBox} aria-label="Investigation workspace">
      <div className={styles.paneHeader}>
        <span className={styles.paneTitle}>Response</span>
        <span className={styles.statusPill} data-state={flow.state.busy?"busy":flow.state.answer?"done":"idle"}>
          <i aria-hidden/>{flow.state.busy?"Investigating":flow.state.answer?"Ready":"Waiting"}
        </span>
      </div>
      <div className={styles.responseBody}><AskPanel flow={{...flow,run:(r)=>{setQuestion("");return flow.run(r);}}}/></div>
    </section>}
    </div>
    {!active&&<>
    <HeroTicker/>
    <ClaimStrip onAsk={askClaim} disabled={busy!=="idle"}/>
    <LiveInvestigation/>
    <section className={styles.cases} aria-label="More ways in">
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