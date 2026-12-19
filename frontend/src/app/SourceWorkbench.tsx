"use client";
import { useState } from "react";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { catalogue, columnLabel, type CatalogueGrid, type SourceSnapshot } from "@/lib/catalogue";
import { SourceInstrument } from "./SourceInstrument";
import styles from "./source.module.css";

/** Follow-up analysis is an exact filter on the same stored dataset, never a
 * new provider request. The selected sample remains provisional until success. */
export function SourceWorkbench({snap,grid}:{snap:SourceSnapshot;grid:CatalogueGrid}) {
  const [current,setCurrent]=useState(grid);
  const [metric,setMetric]=useState(grid.numeric);
  const [filter,setFilter]=useState("");
  const [applied,setApplied]=useState({metric:grid.numeric,filter:""});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [revision,setRevision]=useState(0);
  const metrics=[grid.numeric,...(snap.entry?.schema.filter(c=>c.kind==="quantity"&&c.name!==grid.numeric&&c.name!==grid.outcome).map(c=>c.name)??[])];
  const labels=grid.points[0]?.groups?.map(g=>g.label)??[];
  const dirty=metric!==applied.metric||filter!==applied.filter;
  async function apply(){
    setBusy(true);setError("");
    try{
      const pinnedFootball=snap.entry?.id==="football-pl-2015-16"&&metric==="share"&&grid.group==="opponent_tier"&&grid.outcome==="won";
    const next=await catalogue.analyze({dataset_id:snap.dataset_id,numeric:metric,group:grid.group,outcome:grid.outcome,
        ...(filter&&grid.group?{filter_column:grid.group,filter_value:filter}:{}),
        ...(metric===grid.numeric?{lo:grid.min,hi:grid.max}:{})},pinnedFootball);
      setCurrent(next);setApplied({metric,filter});setRevision(n=>n+1);
    }catch(e){setError(e instanceof Error?e.message:"Could not apply the filter.");}
    finally{setBusy(false);}
  }
  function reset(){
    setMetric(grid.numeric);setFilter("");setApplied({metric:grid.numeric,filter:""});
    setCurrent(grid);setRevision(n=>n+1);setError("");
  }
  return <>
    {(applied.filter||applied.metric!==grid.numeric)&&<div className={styles.activeFilter} role="status"><span>Showing {columnLabel(applied.metric)}{applied.filter?` · ${applied.filter}`:""} · {current.n} rows</span><button onClick={reset} disabled={busy}>Restore original data</button></div>}
    <SourceInstrument key={revision} grid={current} units={snap.units} question={snap.question} composeLayout={revision===0&&snap.origin!=="demo"}/>
    {(metrics.length>1||labels.length>0)&&<section className={styles.followup} aria-label="Explore the same data">
      <div className={styles.followupHead}><SlidersHorizontal size={16}/><strong>Explore the same data</strong>
        {(applied.filter||applied.metric!==grid.numeric)&&<button onClick={reset} disabled={busy}><RotateCcw size={13}/> Reset</button>}
      </div>
      <div className={styles.followupFields}>
        {metrics.length>1&&<label>Measure<select value={metric} disabled={busy} onChange={e=>setMetric(e.target.value)}>
          {metrics.map(m=><option key={m} value={m}>{columnLabel(m)}</option>)}
        </select></label>}
        {!!labels.length&&<label>Only include {columnLabel(grid.group??"")}
          <select value={filter} disabled={busy} onChange={e=>setFilter(e.target.value)}>
            <option value="">All groups</option>{labels.map(l=><option key={l}>{l}</option>)}
          </select></label>}
        <button className={styles.applyFilter} onClick={()=>void apply()} disabled={!dirty||busy}>{busy?"Calculating…":"Apply"}</button>
      </div>
      <small>{applied.filter?`${current.n} rows in ${applied.filter}`:`${current.n} numeric observations`} · Same dataset, no Monid or AI call</small>
      {error&&<p role="alert">{error} Previous result retained.</p>}
    </section>}
  </>;
}
