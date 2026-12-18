"use client";
import {useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, Search, Coffee, CalendarDays, Goal, Database, Layers3, SlidersHorizontal, Plane, ChartNoAxesCombined} from "lucide-react";
import Brand from "./Brand";
import {entryHref} from "./entry-routing";
import styles from "./start.module.css";

const cases=[
 {icon:CalendarDays,title:"Monthly or yearly?",description:"Find the cheapest subscription schedule as your usage changes.",href:"/investigate?case=subscriptions",example:"Nintendo Switch Online",kind:"plans",label:"Live pricing evidence"},
 {icon:Coffee,title:"Buy or keep paying?",description:"See when an upfront purchase beats paying every time.",href:"/decision",example:"Coffee makers, equipment, tools",kind:"ownership",label:"Live product search"},
 {icon:Goal,title:"Does possession win games?",description:"Change the cutoff and opponent mix to challenge the result.",href:"/investigate",example:"380 Premier League matches",kind:"football",label:"Curated match dataset"},
] as const;

function MiniInstrument({kind}:{kind:typeof cases[number]["kind"]}){
 if(kind==="plans")return <div className={styles.mini} aria-hidden="true"><div className={styles.miniTitle}>Cost by month <CalendarDays size={13}/></div><div className={styles.miniBars}>{[1,2,2,3,4,4,5,5,5,5,5,5].map((v,i)=><i key={i} style={{height:v*12+6+"%"}} className={i>=7?styles.barWinner:""}/>)}</div><div className={styles.miniCaption}><span>Monthly</span><span>Annual</span></div></div>;
 if(kind==="ownership")return <div className={styles.mini} aria-hidden="true"><div className={styles.miniTitle}>Cost crossover <Coffee size={13}/></div><div className={styles.crossDiagram}><i className={styles.crossA}/><i className={styles.crossB}/><i className={styles.crossPoint}/></div><div className={styles.miniCaption}><span>Buy once</span><span>Pay per use</span></div></div>;
 return <div className={styles.mini} aria-hidden="true"><div className={styles.miniTitle}>Opponent strength <Goal size={13}/></div><div className={styles.miniMix}>{[["Top 6","42%"],["Middle 8","65%"],["Bottom 6","84%"]].map(([label,width])=><div key={label}><span>{label}</span><i><b style={{width}}/></i></div>)}</div><div className={styles.miniCaption}><span>Compare by tier</span><SlidersHorizontal size={12}/></div></div>;
}

export default function Start() {
 const [mode,setMode]=useState<"comparison"|"ownership">("comparison");
 const [question,setQuestion]=useState("");
 const router=useRouter();
 return <main className={styles.page}>
  <a className="bp-skip" href="#start-content">Skip to questions</a>
  <header className={styles.header}><Brand/><nav><Link href="/investigate">Investigations</Link><Link href="/lab">Analysis lab <ArrowUpRight size={14}/></Link></nav></header>
  <div className={styles.body} id="start-content" tabIndex={-1}>
   <section className={styles.hero}>
    <h1>Every answer has<br/>a <em>breaking point.</em></h1>
    <p>Go beyond an answer. Explore the evidence and find the exact point where your conclusion changes.</p>
    <form className={styles.search} onSubmit={e=>{e.preventDefault();if(question.trim().length>=3)router.push(entryHref(mode,question))}}>
      <label htmlFor="start-question" className="sr-only">{mode==="comparison"?"What do you want to compare?":"What are you considering buying?"}</label>
      <textarea id="start-question" name="question" autoComplete="off" required minLength={3} maxLength={mode==="ownership"?200:400} rows={2} placeholder={mode==="comparison"?"What do you want to compare?":"What are you considering buying?"} value={question} onChange={e=>setQuestion(e.target.value)}/>
      <div className={styles.formBottom}>
       <div className={styles.mode} role="group" aria-label="Question type"><button type="button" aria-pressed={mode==="comparison"} onClick={()=>setMode("comparison")}><Search size={15}/> Compare options</button><button type="button" aria-pressed={mode==="ownership"} onClick={()=>setMode("ownership")}><Coffee size={15}/> Buy vs pay per use</button></div>
       <button className={styles.submit} type="submit" disabled={question.trim().length<3}>Investigate <ArrowRight size={17}/></button>
      </div>
    </form>
    <div className={styles.trust}><span><Layers3 size={15}/> Generative interfaces by OpenUI</span><span><Database size={15}/> Evidence via Monid</span></div>
   </section>
   <section className={styles.cases}>
    <div className={styles.sectionHeader}><h2>Try an investigation</h2><span>Different questions, different workspaces · illustrative previews</span></div>
    <div className={styles.cards}>{cases.map(({icon:Icon,...item})=><Link key={item.href} href={item.href} className={styles.card} prefetch={false}>
       <div className={styles.cardTop}><span className={styles.cardIcon}><Icon size={19}/></span><span className={styles.caseLabel}>{item.label}</span><ArrowUpRight size={18} className={styles.arrow}/></div>
       <h3>{item.title}</h3><p>{item.description}</p><MiniInstrument kind={item.kind}/><div className={styles.example}>{item.example}</div>
    </Link>)}</div>
    <div className={styles.more}><Link href="/investigate?case=airline"><Plane size={16}/> Airline punctuality <ArrowUpRight size={13}/></Link><Link href="/investigate?case=baseball"><ChartNoAxesCombined size={16}/> Saved baseball comparison <ArrowUpRight size={13}/></Link></div>
   </section>
  </div>
 </main>
}
