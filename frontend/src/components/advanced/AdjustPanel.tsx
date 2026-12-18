"use client";

import {useEffect, useState} from "react";
import {ArrowRight, SlidersHorizontal} from "lucide-react";
import {getAdjustOptions, type AdjustChange, type AdjustColumn} from "@/lib/advanced";
import {FollowUpBox} from "./FollowUpBox";
import styles from "./adjust.module.css";

type Mode = "filter" | "measure" | "group";
const display = (s: string) => s.replaceAll("_", " ");
const numeric = (c: AdjustColumn) => Number.isFinite(c.min) && Number.isFinite(c.max);
const matches = (c: AdjustColumn, mode: Mode) => mode === "measure" ? c.can_measure :
  mode === "group" ? c.can_group : numeric(c) || !!c.values?.length;
// Prefer useful group filters over long ID lists and constant columns.
const filterPriority = (c: AdjustColumn) => c.can_group ? 0 : numeric(c) && c.min !== c.max ? 1 :
  c.values && c.values.length > 1 && !c.more_values ? 2 : 3;

export default function AdjustPanel({datasetId, busy, onApply}: {
  datasetId: string; busy: boolean;
  onApply: (text: string, change?: AdjustChange) => Promise<void>;
}) {
  const [open,setOpen] = useState(false);
  return <details className={styles.panel} open={open} onToggle={e => setOpen(e.currentTarget.open)}>
    <summary><SlidersHorizontal size={17}/><b>Adjust this answer</b><span>Filter, measure, group or follow up</span></summary>
    {open && <Options key={datasetId} datasetId={datasetId} busy={busy} onApply={onApply}/>}
  </details>;
}

function Options({datasetId,busy,onApply}: Parameters<typeof AdjustPanel>[0]) {
  const [columns,setColumns] = useState<AdjustColumn[]|null>(null);
  const [error,setError] = useState("");
  const [mode,setMode] = useState<Mode>("filter");
  const [column,setColumn] = useState("");
  const [value,setValue] = useState("");
  const [op,setOp] = useState<"<"|"<="|">"|">=">(">=");
  useEffect(()=>{
    let active=true;
    getAdjustOptions(datasetId).then(r=>{if(active)setColumns(r.columns);},()=>{if(active){setColumns([]);setError("Controls unavailable. You can still type a follow-up.");}});
    return ()=>{active=false;};
  },[datasetId]);
  const options=columns?.filter(c=>matches(c,mode))??[];
  if(mode==="filter")options.sort((a,b)=>filterPriority(a)-filterPriority(b));
  const selected=options.find(c=>c.name===column)??options[0];
  const isNumber=selected?numeric(selected):false;
  const valid=!!selected&&(mode!=="filter"||(isNumber?value.trim()!==""&&Number.isFinite(Number(value)):selected.values?.includes(value)));
  async function apply(){
    if(!selected||!valid||busy)return;
    setError("");
    const name=selected.name;
    const text=mode==="measure"?"Measure "+display(name):mode==="group"?"Group by "+display(name):
      isNumber?display(name)+" "+op+" "+value:"Keep "+display(name)+": "+value;
    const change:AdjustChange={kind:mode,column:name,...(mode==="filter"?(isNumber?{op,value:Number(value)}:{keep:[value]}):{})};
    try{await onApply(text,change);}catch(e){setError(e instanceof Error?e.message:"Could not apply adjustment.");}
  }
  return <div className={styles.body}>
    <p>Change one thing at a time on the current rows.</p>
    {columns===null?<p role="status">Loading available columns…</p>:<><div role="group" aria-label="Adjustment type" className={styles.tabs}>
      {(["filter","measure","group"] as const).map(m=><button type="button" key={m} disabled={busy||!columns.some(c=>matches(c,m))} aria-pressed={mode===m}
        onClick={()=>{setMode(m);setColumn("");setValue("");}}>{m==="filter"?"Keep rows":m==="measure"?"Change measure":"Group by"}</button>)}
    </div>
    {selected&&<form className={styles.fields} onSubmit={e=>{e.preventDefault();void apply();}}>
      <label><span>Column</span><select value={selected.name} disabled={busy} onChange={e=>{setColumn(e.target.value);setValue("");}}>{options.map(c=><option key={c.name} value={c.name}>{display(c.name)}{c.unit?" ("+c.unit+")":""}</option>)}</select></label>
      {mode==="filter"&&(isNumber?<><label><span>Condition</span><select value={op} disabled={busy} onChange={e=>setOp(e.target.value as typeof op)}><option value=">=">At least</option><option value=">">Above</option><option value="<=">At most</option><option value="<">Below</option></select></label>
      <label><span>Value</span><input type="number" step="any" value={value} disabled={busy} placeholder={String(selected.min??"")} onChange={e=>setValue(e.target.value)}/></label></>:<label><span>Value</span><select value={value} disabled={busy} onChange={e=>setValue(e.target.value)}><option value="">Choose a value</option>{selected.values?.map(v=><option key={v} value={v}>{v}</option>)}</select></label>)}
      <button className={styles.apply} type="submit" disabled={!valid||busy}>{busy?"Applying…":"Apply"}<ArrowRight size={14}/></button>
    </form>}
    {selected?.more_values&&mode==="filter"?<p>Showing the first {selected.values?.length} values. Type a follow-up for additional values.</p>:null}</>}
    {error&&<p role="alert">{error}</p>}
    <FollowUpBox disabled={busy} onAsk={onApply}/>
  </div>;
}
