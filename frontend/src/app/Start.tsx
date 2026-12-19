"use client";
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {ArrowRight, ArrowUpRight, Coffee, Table2, LoaderCircle} from "lucide-react";
import {Coins, Goal, FlaskConical} from "lucide-react";
import Brand from "./Brand";
import AskPanel, {useAsk} from "./brain/AskPanel";
import ClaimStrip from "./claims/ClaimStrip";
import styles from "./start.module.css";

export default function Start({initial=""}:{initial?:string}) {
  const [question,setQuestion]=useState(initial);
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
    void flow.run({question:ask});
  }

  function askClaim(claim:string){
    if(flow.state.busy)return;
    setQuestion(claim);
    setProposalErr("");
    void flow.run({question:claim});
  }

  const monidHref="/discover?q="+encodeURIComponent(ask);

  return <main ref={pageRef} className={styles.page}>
   <a className="bp-skip" href="#start-content">Skip to questions</a>
   <header className={styles.header}><Brand/><nav><span className={styles.labTip}><Link href="/lab" aria-describedby="lab-tip">Analysis Lab <ArrowUpRight size={14} aria-hidden="true"/></Link><span id="lab-tip" role="tooltip" className={styles.tip}><b>Breakpoint for your own data.</b> Upload a CSV and run statistical tests on it. Opens in a separate workspace.</span></span></nav></header>
   <div className={styles.body + (active?" "+styles.activeBody:"")} id="start-content" tabIndex={-1}>
    <div className={styles.workspace + (active?" "+styles.activeWorkspace:"")}>
    <section className={styles.hero}>
     {active ? <><button type="button" className={styles.back} onClick={()=>{flow.reset();setQuestion("");setProposalErr("");}}>← Browse questions</button><h1>Ask a question.</h1></> : <><h1>Every answer has<br/>a <em>breaking point.</em></h1><p>Go beyond an answer. Move the cutoff, check the intervals, and see when your conclusion changes.</p></>}
     <form className={styles.search} onSubmit={submit}>
       <label htmlFor="start-question" className="sr-only">What do you want to compare?</label>
       <textarea ref={questionRef} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}} id="start-question" name="question" autoComplete="off" required minLength={3} maxLength={400} rows={active ? 3 : 2} disabled={busy!=="idle"} placeholder="Ask a question or test a claim, e.g. compare two countries…" value={question} onChange={e=>{setQuestion(e.target.value);setProposalErr("")}}/>
       <div className={styles.formBottom}>
        <span className={styles.askHint}>Compare evidence, costs, or your own data.</span>
        <div className={styles.submitActions}>{flow.state.busy&&<button type="button" className={styles.stop} onClick={flow.stop}>Stop</button>}<button className={styles.submit} type="submit" disabled={ask.length<3||busy!=="idle"}>{flow.state.busy?<LoaderCircle className={styles.spin} size={16} aria-hidden="true"/>:null}Investigate <ArrowRight size={16} aria-hidden="true"/></button></div>
       </div>
     </form>
     {proposalErr&&<p className={styles.errLine} role="alert">{proposalErr} {ask.length>=3&&<Link href={monidHref}>Search via Monid instead <ArrowUpRight size={12} aria-hidden="true"/></Link>}</p>}
     <div className={styles.trust}><span>Evidence via Monid &amp; public sources</span><span>Calculated in Python</span><span>OpenUI layouts</span></div>
    </section>

    {active&&<section className={styles.answerPane} aria-label="Investigation workspace"><AskPanel flow={{...flow,run:(r)=>{setQuestion(r.question);return flow.run(r);}}}/></section>}
    </div>
    {!active&&<>
    <ClaimStrip onAsk={askClaim} disabled={busy!=="idle"}/>
    <section className={styles.liveExamples} aria-label="Live evidence examples">
     <div className={styles.sectionHeader}><h2>Try a live investigation</h2><span>Free Monid search · review sources before calculating</span></div>
     <div className={styles.liveCards}>
       <Link href="/investigate?case=subscriptions"><span className={styles.cardIcon}><Coins size={19} aria-hidden="true"/></span><div><strong>When should I switch to an annual plan?</strong><small>Compare real membership prices across durations.</small></div><ArrowRight size={17} aria-hidden="true"/></Link>
       <Link href="/decision"><span className={styles.cardIcon}><Coffee size={19} aria-hidden="true"/></span><div><strong>When does buying become cheaper?</strong><small>Find a product price and explore the break-even.</small></div><ArrowRight size={17} aria-hidden="true"/></Link>
     </div>
    </section>
    <section className={styles.cases} aria-label="More ways in">
     <div className={styles.more}>
      <Link href="/text"><Table2 size={16} aria-hidden="true"/> Bring your own table <ArrowUpRight size={13} aria-hidden="true"/></Link>
      <Link href="/investigate?case=baseball"><Goal size={16} aria-hidden="true"/> Saved baseball comparison <ArrowUpRight size={13} aria-hidden="true"/></Link>
      <Link href="/demo"><FlaskConical size={16} aria-hidden="true"/> Offline demo: 120 students, no network <ArrowUpRight size={13} aria-hidden="true"/></Link>
    </div>
    </section>
    </>}
   </div>
  </main>;
}