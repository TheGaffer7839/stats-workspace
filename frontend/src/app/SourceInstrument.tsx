"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { createLibrary, defineComponent, Renderer } from "@openuidev/react-lang";
import { parseMessage } from "@openuidev/lang-core";
import { z } from "zod/v4";
import LayoutDetails from "./LayoutDetails";
import { sourceDescriptions, sourceFallback, sourceLayouts, validSourceReport } from "./source-spec";
import {
  columnLabel, crossingBracket, fmtCutoff, fmtPp, fmtRate, fmtUnit, medianThreshold,
  thresholdView, verdictAt, type CatalogueGrid, type VerdictKind,
} from "@/lib/catalogue";
import styles from "./source.module.css";

const VERDICT_CLASS: Record<VerdictKind, string> = {
  supported: styles.vSupported, weaker: styles.vWeaker, disappears: styles.vDisappears,
  reverses: styles.vReverses, insufficient: styles.vInsufficient,
};
type State = { grid: CatalogueGrid; units: Record<string,string>; t: number; setT: (t:number)=>void };
const StateContext = createContext<State | null>(null);
function useSource() {
  const state = useContext(StateContext);
  if (!state) throw Error("Source context missing");
  const {grid, units, t} = state;
  const unit = fmtUnit(units[grid.numeric]);
  const metric = grid.numeric==="share"&&grid.outcome==="won"?"Completed-pass share":columnLabel(grid.numeric);
  const rateLabel=grid.outcome==="won"?"Win rate":grid.outcome?`${columnLabel(grid.outcome)} rate`:"";
  const label = (n:number) => fmtCutoff(grid,n) + (unit === "%" ? "%" : unit ? " " + unit : "");
  return {...state, defaultT:medianThreshold(grid), view:thresholdView(grid,t), label,metric,rateLabel};
}
function CutoffView() {
  const {grid,t,setT,defaultT,label,metric} = useSource();
  const cross = crossingBracket(grid);
  const index = grid.points.findIndex(p=>p.t===t);
  const values = grid.points.map(p => grid.outcome
    ? p.above.rate != null && p.below.rate != null ? p.above.rate-p.below.rate : null
    : p.share_above-0.5);
  const maxAbs=Math.max(...values.map(v=>Math.abs(v??0)),0.05);
  const pos=(v:number)=>(v-grid.min)/(grid.max-grid.min||1)*100;
  return <section className={styles.instrument} aria-label="Threshold control">
    <div className={styles.headRow}><div><span className={styles.eyebrow}>Move the cutoff</span>
      <h2 className={styles.headline}>How does the answer change?</h2></div>
      <div className={styles.defaultChip}><button onClick={()=>setT(defaultT)}>Reset to {label(defaultT)}</button></div>
    </div>
    <div className={styles.sliderBlock}>
      <input type="range" min={0} max={grid.points.length-1} step={1} value={index}
        aria-label={`Cutoff for ${metric}`} aria-valuetext={label(t)}
        style={{background:`linear-gradient(90deg, var(--bp-accent) ${pos(t)}%, var(--bp-edge) ${pos(t)}%)`}}
        onChange={e=>setT(grid.points[Number(e.target.value)].t)}/>
      <div className={styles.sliderMarks} aria-hidden="true">
        {cross && <span className={styles.crossMark} style={{left:pos(cross.estimated)+"%"}}/>}
        <span className={styles.nowMark} style={{left:pos(t)+"%"}}/>
        <span className={styles.minLabel}>{label(grid.min)}</span>
        <span className={styles.maxLabel}>{label(grid.max)}</span>
      </div>
      <div className={styles.sliderLabel}>
        <span className={styles.currentT}>Cutoff <b>{label(t)}</b></span>
        <span className={styles.sliderHint}>{cross ? `Lead reverses between ${label(cross.before)} and ${label(cross.after)}` : grid.outcome ? "No observed reversal in this range." : "Share of values at or above the cutoff."}</span>
      </div>
    </div>
    <div className={styles.chart} aria-label="Observed gaps across sampled cutoffs">
      {values.map((v,i)=><button type="button" className={styles.chartBar} key={i}
        title={`Exact sampled cutoff: ${grid.points[i].t}`} aria-label={`Select cutoff ${label(grid.points[i].t)}`} aria-pressed={grid.points[i].t===t}
        tabIndex={-1} onClick={()=>setT(grid.points[i].t)}>
        {v!==null&&<i className={v>=0?styles.chartUp:styles.chartDown}
          style={{height:Math.max(1,Math.abs(v)/maxAbs*45)+"%"}}/>}
      </button>)}
      {cross&&<i className={styles.chartCross} style={{left:pos(cross.estimated)+"%"}}/>}
      <i className={styles.chartNow} style={{left:pos(t)+"%"}}/>
    </div>
    <div className={styles.legend}>
      <span><i className={styles.chartUp}/>{grid.outcome?"Above leads":"Majority above"}</span>
      <span><i className={styles.chartDown}/>{grid.outcome?"Below leads":"Majority below"}</span>
      <span>{grid.points.length} sampled cutoffs{cross?" · marker is illustrative":""}</span>
    </div>
    {cross && <div className={styles.crossPanel}>
      <div><strong>Inspect the reversal</strong><p>Two calculated cutoffs where the observed lead changes sides.</p></div>
      <div className={styles.crossChoices}>
        {([cross.before,cross.after] as const).map((sample,i)=>{
          const v=thresholdView(grid,sample);
          return <button type="button" key={sample} aria-pressed={t===sample} onClick={()=>setT(sample)} title={`Exact sampled cutoff: ${sample}`}>
            <span>{i===0?"Before":"After"} · {label(sample)}</span>
            <strong>{v.gap===null?"—":fmtPp(v.gap)}</strong>
            <small>{v.leader==="above"?"Above leads":v.leader==="below"?"Below leads":"Tied"}</small>
          </button>;
        })}
      </div>
    </div>}
  </section>;
}
function AnswerView() {
  const {grid,t,defaultT,view,label,metric,rateLabel}=useSource();
  const verdict=verdictAt(grid,defaultT,t);
  return <section className={styles.instrument} aria-label="Current answer">
    <span className={styles.eyebrow}>Current answer</span>
    <div role="status" className={styles.verdict+" "+VERDICT_CLASS[verdict.kind]}>
      <b>{verdict.title}</b><p>{verdict.detail}</p>{verdict.caution&&<small>{verdict.caution}</small>}
    </div>
    <div className={styles.faces}>
      {(["above","below"] as const).map(side=>{
        const v=view[side];
        return <div key={side} className={styles.face+(side==="below"?" "+styles.faceRight:"")}>
          <span className={styles.faceTitle}>{metric} {side==="above"?"≥":"<"} {label(t)}</span>
          <div className={styles.faceNumbers}><span className={styles.faceN}>{v.n}</span>
            <span className={styles.faceSub}>{fmtRate(v.share)} of {grid.n} rows</span>
            {v.rate!==null&&<span className={styles.faceRate}>{rateLabel} {fmtRate(v.rate)}
              {v.ci&&` · 95% CI ${fmtRate(v.ci[0])}–${fmtRate(v.ci[1])}`}</span>}
          </div>
        </div>;
      })}
      <div className={styles.gapBox}>
        <span className={styles.gapPp}>{view.gap!==null?fmtPp(view.gap):grid.outcome?"—":fmtRate(view.above.share)}</span>
        <span className={styles.gapLead}>{view.leader==="above"?"Above side leads":view.leader==="below"?"Below side leads":view.leader==="tied"?"Tied at this cutoff":grid.outcome?"No rate comparison":"Of observations at or above"}</span>
      </div>
    </div>
  </section>;
}
function GroupsView() {
  const {grid,view,rateLabel}=useSource();
  return <section className={styles.instrument} aria-label="Group breakdown">
    <span className={styles.groupsTitle}>By {columnLabel(grid.group??"")} · share at or above the cutoff</span>
    {view.groups?.map(g=><div className={styles.groupRow} key={g.label}>
      <span className={styles.groupLabel}>{g.label} <small>n={g.n}</small></span>
      <span className={styles.groupTrack}><i className={styles.groupFill} style={{width:(g.shareAbove??0)*100+"%"}}/></span>
      <span className={styles.groupValue}>{g.shareAbove===null?"—":fmtRate(g.shareAbove)}{g.rateAbove!==null&&` · ${rateLabel} ${fmtRate(g.rateAbove)}`}</span>
    </div>)}
  </section>;
}

const Answer=defineComponent({name:"Answer",description:sourceDescriptions.Answer,props:z.object({}),component:AnswerView});
const Cutoff=defineComponent({name:"Cutoff",description:sourceDescriptions.Cutoff,props:z.object({}),component:CutoffView});
const Groups=defineComponent({name:"Groups",description:sourceDescriptions.Groups,props:z.object({}),component:GroupsView});
const SourceReport=defineComponent({
  name:"SourceReport",description:"Compose a source workbench. Choose a layout and order of independent instruments.",
  props:z.object({children:z.array(z.union([Answer.ref,Cutoff.ref,Groups.ref])),layout:sourceLayouts}),
  component:({props,renderNode})=><div className={styles.composedReport} data-layout={props.layout}>{renderNode(props.children)}</div>,
});
const library=createLibrary({root:"SourceReport",components:[SourceReport,Answer,Cutoff,Groups]});

export function SourceInstrument({grid,units,question,composeLayout=true}:{grid:CatalogueGrid;units:Record<string,string>;question?:string|null;composeLayout?:boolean}) {
  const [t,setT]=useState(()=>medianThreshold(grid));
  const hasGroup=!!grid.group&&grid.points.some(p=>p.groups?.length);
  const fallback=sourceFallback(!!grid.outcome,hasGroup);
  const [program,setProgram]=useState(fallback);
  const [status,setStatus]=useState("Default OpenUI layout");
  const [streaming,setStreaming]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    let active=true;
    if(!composeLayout)return;
    async function compose(){
      setStreaming(true);
      setProgram(fallback);
      try {
        const res=await fetch("/api/investigation",{
          method:"POST",headers:{"Content-Type":"application/json"},signal:controller.signal,
          body:JSON.stringify({kind:"source",claim:(question??"Explore this dataset").slice(0,400),
            metric:grid.numeric.slice(0,100),segment:grid.group?.slice(0,100),outcome:!!grid.outcome,group:hasGroup}),
        });
        if(!res.ok)throw Error("Composition unavailable");
        const reader=res.body?.getReader();
        if(!reader)throw Error("Empty layout");
        const decoder=new TextDecoder();
        let text="";
        while(true){
          const {done,value}=await reader.read();
          text+=decoder.decode(value,{stream:!done});
          if(text.length>4000){await reader.cancel();throw Error("Layout too long");}
          if(done)break;
        }
        if(!validSourceReport(text,hasGroup))throw Error("Invalid generated layout");
        if(active){setProgram(parseMessage(text).content);setStatus("AI-generated OpenUI layout");}
      }catch{
        if(active){setProgram(fallback);setStatus("Default OpenUI layout");}
      }finally{if(active)setStreaming(false);}
    }
    void compose();
    return ()=>{active=false;controller.abort();};
  },[fallback,grid.numeric,grid.group,grid.outcome,hasGroup,question,composeLayout]);
  return <StateContext.Provider value={{grid,units,t,setT}}>
    <LayoutDetails program={program} status={status} streaming={streaming}/>
    <Renderer library={library} response={program} isStreaming={false}/>
  </StateContext.Provider>;
}
