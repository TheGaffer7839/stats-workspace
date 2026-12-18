"use client";
import { createContext,useContext } from "react";
import { CalendarDays, ReceiptText, CheckCircle2 } from "lucide-react";
import { optimize,money,fixedCost,type PlanSet } from "./plan-math";
import styles from "./investigation.module.css";

export const PlanContext=createContext<{data:PlanSet;months:number;change:(n:number)=>void}>({data:{region:"",tier:"",currency:"USD",plans:[{months:1,cents:1,source_label:"1 month"}]},months:6,change:()=>{}});
const title=(n:number)=>n===1?"Monthly":n===3?"Quarterly":n===12?"Annual":n+"-month";
export function DurationView(){
  const {months,change}=useContext(PlanContext);
  return <section className={styles.weight}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Your usage</span><h2>How long will you need it?</h2></div><CalendarDays size={20}/></div>
    <strong className={styles.monthNumber}>{months} <small>{months===1?"month":"months"}</small></strong>
    <p>Adjust your expected subscription duration. Costs update instantly.</p>
    <label className={styles.rangeLabel}>Months of continuous access<input type="range" min={1} max={24} step={1} value={months} onChange={e=>change(e.target.valueAsNumber)}/></label>
    <div className={styles.presets}>{[1,3,6,12,24].map(n=><button className={months===n?styles.selected:""} key={n} onClick={()=>change(n)}>{n} mo</button>)}</div>
  </section>
}
export function PlanVerdictView(){
  const {data,months}=useContext(PlanContext);
  const best=optimize(data.plans,months);
  const monthly=data.plans.find(p=>p.months===1);
  const names=best.counts.flatMap((n,i)=>n?[n+" × "+title(data.plans[i].months).toLowerCase()]:[]);
  return <section className={styles.verdict} aria-live="polite">
    <div className={styles.cardHeader}><span className={styles.eyebrow}>Lowest total cost</span><span className={styles.mode}>{months} mo</span></div>
    <h2>{money(best.cents)}</h2>
    <p>{names.join(" + ")}</p>
    <div className={styles.scoreList}><div className={styles.score}><span>Access covered</span><strong>{best.covered} mo</strong></div>
    {monthly&&<div className={styles.score}><span>Saved vs monthly</span><strong>{money(fixedCost(monthly,months)-best.cents)}</strong></div>}</div>
    <div className={styles.verdictFoot}><span>Unused access</span><strong>{best.covered-months} mo</strong></div>
  </section>
}
export function CostCurveView(){
  const {data,months,change}=useContext(PlanContext);
  const horizon=Math.max(12,months);
  const costs=Array.from({length:horizon},(_,i)=>optimize(data.plans,i+1).cents);
  const monthly=data.plans.find(p=>p.months===1);
  const highest=Math.max(...costs,monthly?fixedCost(monthly,horizon):0);
  return <section className={styles.planCurve}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Cost over time</span><h2>When does a longer plan pay off?</h2></div><span className={styles.number}>{money(costs[months-1])}</span></div>
    <div className={styles.legend}><span><i style={{background:"#4f5bd5"}}/>Cheapest schedule</span>{monthly&&<span><i style={{background:"#cbd0dc"}}/>Monthly only</span>}</div>
    <div className={styles.costBars}>{costs.map((v,i)=><button key={i} className={i===months-1?styles.costSelected:""} aria-label={`${i+1} ${i===0?"month":"months"}, ${money(v)}`} title={`${i+1} ${i===0?"month":"months"} · ${money(v)}`} onClick={()=>change(i+1)}>
      <span className={styles.costBarTrack}>{monthly&&<i style={{height:100*fixedCost(monthly,i+1)/highest+"%"}}/>}<b style={{height:100*v/highest+"%"}}/></span><small>{i+1}</small>
    </button>)}</div><p>Click a month to compare the actual purchase costs, including any unused prepaid time.</p>
  </section>
}
export function PlanPricesView(){
  const {data,months}=useContext(PlanContext);
  return <section className={styles.records}><div className={styles.cardHeader}><div><span className={styles.eyebrow}>Source prices</span><h2>Compare individual terms</h2></div><ReceiptText size={20}/></div>
    <table><thead><tr><th>Term</th><th>Upfront price</th><th>Total for {months} mo</th></tr></thead><tbody>{data.plans.map(p=><tr key={p.months}><th>{title(p.months)}<small>{p.source_label}</small></th><td><strong>{money(p.cents)}</strong><small>{money(p.cents/p.months)}/mo effective</small></td><td><strong>{money(fixedCost(p,months))}</strong><small>{Math.ceil(months/p.months)} purchase(s)</small></td></tr>)}</tbody></table>
  </section>
}
export function ScheduleView(){
  const {data,months}=useContext(PlanContext);
  const best=optimize(data.plans,months);
  return <section className={styles.schedule}><div className={styles.cardHeader}><div><span className={styles.eyebrow}>Purchase schedule</span><h2>How to cover your usage</h2></div><CheckCircle2 size={20}/></div>
    {best.counts.map((n,i)=>n>0&&<div className={styles.scheduleRow} key={i}><span>{n} × {title(data.plans[i].months)} membership</span><strong>{money(n*data.plans[i].cents)}</strong></div>)}
    <div className={styles.scheduleRow}><strong>Total subscription payments</strong><strong>{money(best.cents)}</strong></div><p>Assumes continuous access, unchanged prices, same membership tier and repeat purchases. Excludes taxes, promotions and auto-renewal. {best.covered>months?`${best.covered-months} month(s) of prepaid access are unused.`:"No unused access."} Verify terms before purchase.</p>
  </section>
}
