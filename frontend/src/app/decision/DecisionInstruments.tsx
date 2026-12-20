"use client";
import { createContext,useContext } from "react";
import { CheckCircle2, ExternalLink, SlidersHorizontal, Grid3X3 } from "lucide-react";
import { calculate,scenarioGrid,currencyText,type Inputs,type Currency,type Quote } from "./math";
import { ReceiptTrail,type Receipt } from "../EvidenceInstruments";
import styles from "./decision.module.css";

type DecisionState={inputs:Inputs;change:(value:Partial<Inputs>)=>void;currency:Currency;quote:Quote;receipts:Receipt[]};
export const DecisionContext=createContext<DecisionState|null>(null);
function useDecision(){const value=useContext(DecisionContext);if(!value)throw Error("No decision evidence");return value}
export function OutcomeView(){
 const {inputs,currency}=useDecision(),r=calculate(inputs),f=(n:number)=>currencyText(n,currency);
 return <section className={styles.outcome} aria-live="polite">
  <span className={styles.kicker}>At {inputs.months} {inputs.months===1?"month":"months"}</span>
  <h2>{r.leader==="buy"?"Buying costs less":r.leader==="repeat"?"Paying per use costs less":"Both cost the same"}</h2>
  <div className={styles.big}>{f(Math.abs(r.gap))}</div><p>{r.leader==="tie"?"Difference":"Potential cost difference"}</p>
  <div className={styles.outcomeRow}><span>Buy & operate</span><strong>{f(r.buy)}</strong></div>
  <div className={styles.outcomeRow}><span>Continue paying per use</span><strong>{f(r.repeat)}</strong></div>
  <div className={styles.outcomeFoot}>{r.firstWin===null?"No crossover under these assumptions":r.firstWin===1?"Buying wins in the first month":`Buying first wins in month ${r.firstWin}`}</div>
 </section>
}
export function AssumptionsView(){
 const {inputs,change,currency}=useDecision();
 const fields=[{key:"outside",label:"Pay-per-use price"},{key:"own",label:"Cost per use after buying"},{key:"maintenance",label:"Monthly fixed cost"}] as const;
 return <section className={styles.panel}>
  <div className={styles.panelHeader}><div><span className={styles.kicker}>Your assumptions</span><h2>Make it your decision</h2></div><SlidersHorizontal size={19}/></div>
  <p>The running costs and usage start as illustrative assumptions, not retrieved prices. Replace them with what you actually pay.</p>
  <div className={styles.control}><label htmlFor="uses">Uses per month</label><strong>{inputs.uses}</strong></div>
  <input id="uses" type="range" min={0} max={120} value={inputs.uses} onChange={e=>change({uses:e.target.valueAsNumber})}/>
  <div className={styles.control}><label htmlFor="months">Months of use</label><strong>{inputs.months}</strong></div>
  <input id="months" type="range" min={1} max={36} value={inputs.months} onChange={e=>change({months:e.target.valueAsNumber})}/>
  <div className={styles.smallFields}>{fields.map(x=><label key={x.key}>{x.label}<div><span>{currency}</span><input type="number" min={0} max={1000000} step=".01" value={inputs[x.key]/100} onChange={e=>{const n=e.target.valueAsNumber;if(Number.isFinite(n))change({[x.key]:Math.max(0,Math.min(100000000,Math.round(n*100)))})}}/></div></label>)}</div>
 </section>
}
export function CostLinesView(){
 const {inputs,change,currency}=useDecision(),result=calculate(inputs);
 const horizon=Math.max(12,inputs.months,Math.min(36,result.firstWin??12));
 const values=Array.from({length:horizon+1},(_,m)=>({buy:inputs.upfront+m*(inputs.own*inputs.uses+inputs.maintenance),repeat:m*inputs.outside*inputs.uses}));
 const max=Math.max(1,...values.flatMap(v=>[v.buy,v.repeat]));
 const X=(m:number)=>55+m/horizon*460,Y=(n:number)=>156-n/max*132;
 const path=(key:"buy"|"repeat")=>values.map((v,i)=>(i?"L":"M")+X(i)+" "+Y(v[key])).join(" ");
 return <section className={styles.panel}>
  <div className={styles.panelHeader}><div><span className={styles.kicker}>Sensitivity</span><h2>When does buying first cost less?</h2></div><strong>{result.firstWin===null?"Never":result.firstWin+" mo"}</strong></div>
  <div className={styles.legend}><span><i style={{background:"var(--bp-accent)"}}/>Buy & operate</span><span><i style={{background:"var(--warn)"}}/>Pay per use</span></div>
  <svg viewBox="0 0 545 183" className={styles.chart} role="img" aria-label="Total projected costs by month, including purchase cost">
   {[0,.25,.5,.75,1].map(t=><g key={t}><path d={`M55 ${Y(max*t)}H515`} stroke="var(--bp-edge)"/><text x="48" y={Y(max*t)+3} textAnchor="end" fontSize="9" fill="var(--bp-muted)">{currencyText(Math.round(max*t),currency)}</text></g>)}
   {result.firstWin!==null&&result.firstWin<=horizon&&<path d={`M${X(result.firstWin)} 16V156`} stroke="var(--bp-accent)" strokeDasharray="3 4"/>}
   <path d={path("buy")} fill="none" stroke="var(--bp-accent)" strokeWidth="3"/>
   <path d={path("repeat")} fill="none" stroke="var(--warn)" strokeWidth="3"/>
   <path d={`M${X(inputs.months)} 15V156`} stroke="var(--bp-edge-hi)" opacity=".4"/>
   <circle cx={X(inputs.months)} cy={Y(result.buy)} r="5" fill="var(--bp-accent)" stroke="var(--bp-edge)"/>
   <circle cx={X(inputs.months)} cy={Y(result.repeat)} r="5" fill="var(--warn)" stroke="var(--bp-edge)"/>
   <text x="55" y="177" fontSize="10" fill="var(--bp-muted)">Today</text><text x="515" y="177" fontSize="10" textAnchor="end" fill="var(--bp-muted)">{horizon} months</text>
  </svg>
  <div className={styles.quick}>{[3,6,12,24,36].map(n=><button className={n===inputs.months?styles.active:""} key={n} onClick={()=>change({months:n})}>{n} mo</button>)}</div>
 </section>
}
export function ScenarioMapView(){
 const {inputs,change,currency}=useDecision();
 const {months,rows}=scenarioGrid(inputs);
 const f=(n:number)=>currencyText(Math.abs(n),currency);
 return <section className={styles.panel}>
  <div className={styles.panelHeader}><div><span className={styles.kicker}>Usage × duration</span><h2>Where does buying make sense?</h2></div><Grid3X3 size={21}/></div>
  <p>Select any scenario to update the entire decision. Each cell shows the cheaper option and the projected cost difference.</p>
  <div className={styles.mapLegend}><span><i className={styles.mapBuy}/> Buy</span><span><i className={styles.mapRepeat}/> Pay per use</span><span><i className={styles.mapTie}/> Tie</span></div>
    <p className={styles.mapHint}>Scroll horizontally if needed →</p>
   <div className={styles.mapScroll} tabIndex={0} role="region" aria-label="Scrollable decision scenario map">
   <table className={styles.mapTable}><caption className="sr-only">Projected cost differences by monthly usage and months of ownership</caption>
    <thead><tr><th scope="col">Uses / mo</th>{months.map(m=><th key={m} scope="col">{m} mo</th>)}</tr></thead>
    <tbody>{rows.map(row=><tr key={row.uses}><th scope="row">{row.uses}</th>{row.cells.map(cell=>{
      const selected=row.uses===inputs.uses&&cell.months===inputs.months;
      const label=cell.leader==="buy"?"Buy":cell.leader==="repeat"?"Per use":"Tie";
      return <td key={cell.months}><button type="button" className={cell.leader==="buy"?styles.mapBuy:cell.leader==="repeat"?styles.mapRepeat:styles.mapTie} aria-pressed={selected} aria-label={row.uses+" uses per month, "+cell.months+" months: "+label+", "+f(cell.gap)+" difference"} onClick={()=>change({uses:row.uses,months:cell.months})}><strong>{label}</strong><small>{f(cell.gap)}</small></button></td>
    })}</tr>)}</tbody>
   </table>
  </div>
  <div className={styles.mapSelection}><span>Selected scenario</span><strong>{inputs.uses} uses/mo · {inputs.months} {inputs.months===1?"month":"months"}</strong></div>
 </section>
}
export function LimitsView(){
 const {inputs,currency,change}=useDecision(),result=calculate(inputs);
 return <section className={styles.panel}><span className={styles.kicker}>Break-even usage</span><h2>How often would you need to use it?</h2><div className={styles.limit}>{result.minimumUses===null?"No switch":result.minimumUses+" uses/mo"}</div><p>Minimum usage for the purchase to cost strictly less within {inputs.months} {inputs.months===1?"month":"months"}. {currencyText(result.saving,currency)} monthly savings at your current usage.</p>{result.minimumUses!==null&&result.minimumUses<=120&&<button onClick={()=>change({uses:result.minimumUses!})}>Try that usage</button>}</section>
}
export function SourcesView(){
 const {quote,receipts,currency}=useDecision();
 return <section className={styles.panel}><span className={styles.kicker}>Evidence & cost</span><h2>Where the number came from</h2><div className={styles.selected}><CheckCircle2 size={18}/><div><strong>{currencyText(quote.cents,currency)} · chosen by you</strong><p>{quote.context}</p>{quote.url&&<a href={quote.url} target="_blank" rel="noopener noreferrer">Open source <ExternalLink size={12}/></a>}<small>{quote.provenance==="manual"?"User assumption, no source verification":quote.provenance==="shopping"?"Shopping result, not a checkout quote":quote.historical?"Historical/list price mention, not a current offer":"Literal page price mention, not a checkout quote"}</small></div></div><ReceiptTrail receipts={receipts}/><p>Simple cost comparison assumes constant prices and usage; excludes resale value, financing, taxes and unentered costs. Confirm the product, currency, variant and final price.</p></section>
}
