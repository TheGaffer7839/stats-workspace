"use client";
import {useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, Search, Coffee, CalendarDays, Goal, Plane, ChartNoAxesCombined, SlidersHorizontal, Check, Database, MoveRight} from "lucide-react";
import Brand from "./Brand";
import {calculate,currencyText} from "./decision/math";
import {entryHref} from "./entry-routing";
import styles from "./start.module.css";

const cases=[
 {icon:CalendarDays, title:"Monthly or yearly?", description:"Find the cheapest subscription schedule.", href:"/investigate?case=subscriptions", example:"Nintendo Switch Online", label:"Live evidence"},
 {icon:Coffee, title:"Buy or keep paying?", description:"Discover how much use makes ownership worth it.", href:"/decision", example:"Coffee, tools, equipment", label:"Live evidence"},
 {icon:Goal, title:"Does possession win games?", description:"See how opponent strength changes the result.", href:"/investigate", example:"380 Premier League matches", label:"Verified dataset"},
 {icon:Plane, title:"Which airline was more punctual?", description:"Compare the same historical data on equal terms.", href:"/investigate?case=airline", example:"Five cities, two airlines", label:"Live evidence"},
];

export default function Start() {
 const [mode,setMode]=useState<"comparison"|"ownership">("comparison");
 const [question,setQuestion]=useState("");
 const [uses,setUses]=useState(3);
 const router=useRouter();
 const model={upfront:5500,outside:400,own:75,maintenance:0,uses,months:6};
 const answer=calculate(model);
 const f=(n:number)=>currencyText(n,"USD");
 const max=Math.max(answer.buy,answer.repeat,1)*1.14;
 const y=(n:number)=>135-n/max*102;
 return <main className={styles.page}>
  <header className={styles.header}><Brand/><nav><Link href="/investigate">Investigations</Link><Link href="/lab">Analysis lab <ArrowUpRight size={14}/></Link></nav></header>
  <div className={styles.body}>
   <section className={styles.hero}>
    <div className={styles.heroCopy}><h1>Don’t just get<br className={styles.lineBreak}/> an answer.<br/><em>Find what changes it.</em></h1><p>Compare real evidence, explore the trade-offs, and see exactly when a different choice makes more sense.</p>
      <form className={styles.search} onSubmit={e=>{e.preventDefault();if(question.trim().length>=3)router.push(entryHref(mode,question))}}>
       <div className={styles.mode} role="group" aria-label="Question type"><button type="button" aria-pressed={mode==="comparison"} onClick={()=>setMode("comparison")}><Search size={14}/> Compare options</button><button type="button" aria-pressed={mode==="ownership"} onClick={()=>setMode("ownership")}><Coffee size={14}/> Buy vs pay per use</button></div>
       <label htmlFor="start-question">{mode==="comparison"?"What do you want to compare?":"What are you considering buying?"}</label>
       <div className={styles.inputRow}><input id="start-question" required minLength={3} maxLength={mode==="ownership"?200:400} placeholder={mode==="comparison"?"e.g. Monthly or annual subscription?":"e.g. A stovetop coffee maker"} value={question} onChange={e=>setQuestion(e.target.value)}/><button type="submit" disabled={question.trim().length<3} aria-label="Open investigation"><ArrowRight size={20}/></button></div>
       <small>{mode==="comparison"?"Best for subscription prices and comparisons with count tables.":"Find product prices or enter your own assumptions."}</small>
      </form>
      <div className={styles.trust}><span><Database size={15}/> Evidence via Monid</span><span><SlidersHorizontal size={15}/> Adaptive UI via OpenUI</span></div>
    </div>
    <aside className={styles.preview} aria-label="Interactive illustrative purchase scenario">
      <div className={styles.previewTop}><span><Coffee size={16}/> Coffee maker vs café</span><span>Example scenario</span></div>
      <div className={styles.previewBody}>
        <span className={styles.resultLabel}>After 6 months</span><h2>{answer.leader==="buy"?"Buying costs less":answer.leader==="repeat"?"Pay per use costs less":"Both cost the same"}</h2>
        <div className={styles.big}>{f(Math.abs(answer.gap))}<small> difference</small></div>
        <div className={styles.chartWrap}>
          <div className={styles.legend}><span><i/> Buy & run</span><span><i/> Pay per use</span></div>
          <svg viewBox="0 0 300 155" role="img" aria-label="Illustrative cumulative cost chart over six months">
            {[0,.33,.66,1].map((n,i)=><g key={i}><path d={`M46 ${y(max*n)}H290`} stroke="#e6e4ed"/><text x="40" y={y(max*n)+3} textAnchor="end" fontSize="9" fill="#717185">{f(Math.round(max*n))}</text></g>)}
            <path d={`M46 ${y(model.upfront)}L290 ${y(answer.buy)}`} stroke="#5b4fd6" strokeWidth="3" strokeLinecap="round" fill="none"/>
            <path d={`M46 ${y(0)}L290 ${y(answer.repeat)}`} stroke="#c47a36" strokeWidth="3" strokeLinecap="round" fill="none"/>
            <circle cx="290" cy={y(answer.buy)} r="4" fill="#5b4fd6"/><circle cx="290" cy={y(answer.repeat)} r="4" fill="#c47a36"/>
            <text x="46" y="152" fontSize="10" fill="#717185">Today</text><text x="290" y="152" textAnchor="end" fontSize="10" fill="#717185">6 months</text>
          </svg>
        </div>
        <div className={styles.sliderLabel}><label htmlFor="hero-usage">Coffees per month</label><strong>{uses}</strong></div>
        <input className={styles.slider} id="hero-usage" type="range" min={0} max={10} value={uses} onChange={e=>setUses(e.target.valueAsNumber)}/>
        <div className={styles.previewBottom}><span>{answer.minimumUses} uses/month to make buying cheaper</span><button onClick={()=>setUses(uses===2?3:2)}>{uses===2?"Try 3":"Try 2"} <MoveRight size={13}/></button></div>
        <p className={styles.exampleNote}>Illustrative assumptions: $55 upfront, $4 café and $0.75 homemade coffee. No live price claimed.</p>
      </div>
    </aside>
   </section>
   <section className={styles.cases}><div className={styles.sectionHeader}><h2>Start with a real question</h2><Link href="/investigate?case=baseball">Saved baseball case <ArrowRight size={14}/></Link></div>
    <div className={styles.cards}>{cases.map(({icon:Icon,...item})=><Link key={item.href} href={item.href} className={styles.card} prefetch={false}>
       <span className={styles.cardIcon}><Icon size={23}/></span><span className={styles.caseLabel}>{item.label}</span><h3>{item.title}</h3><p>{item.description}</p><div><span>{item.example}</span><ArrowUpRight size={17}/></div>
    </Link>)}</div>
   </section>
   <footer className={styles.footer}><span><Check size={14}/> Calculated, not guessed.</span><span>Evidence and methodology are visible in every report.</span><Link href="/investigate?case=baseball"><ChartNoAxesCombined size={14}/> Explore offline</Link></footer>
  </div>
 </main>
}
