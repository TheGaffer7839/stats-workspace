"use client";
import { createContext, useContext, useState } from "react";
import {receiptTotals} from "./receipt-math";
import { CheckCircle2, ExternalLink, Search, ScanLine, Play, GitCompareArrows, ShieldCheck, Copy, Check, ChevronDown } from "lucide-react";
import { sourceDifferences, type Candidate, type SourceCheck } from "./source-discovery";
import styles from "./investigation.module.css";

export type Receipt = {provider:string; endpoint:string; reported_cost:{value:number}; completed_at?:string; run_id?:string; cache_hit?:boolean; selection?:{query?:string;discovery_rank:number|null;inspected_price:{amount:{value:number;currency:string}};considered?:{provider:string;endpoint:string;free:boolean}[]}};
export type Audit = {selected:Candidate; candidates:Candidate[]; checks:SourceCheck[]; receipts:Receipt[]};
export const AuditContext=createContext<{audit:Audit|null; select:(candidate:Candidate)=>void}>({audit:null,select:()=>{}});
const usd=(value:number)=>"USD "+value.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:6});
function ReceiptRow({r}:{r:Receipt}){
 const [copied,setCopied]=useState(false);
 const rank=r.selection?.discovery_rank;
 const candidates=r.selection?.considered??[];
 async function copy(){
   if(!r.run_id)return;
   try{await navigator.clipboard.writeText(r.run_id);setCopied(true)}catch{setCopied(false)}
 }
 return <div className={styles.receiptEntry}>
   <div className={styles.cardHeader}><div className={styles.receiptIdentity}><strong translate="no">{r.provider}</strong><code translate="no">{r.endpoint}</code></div><div className={styles.receiptAmount}><span className={styles.receiptCost}>{usd(r.reported_cost.value)}</span><small>{r.cache_hit?"Original run cost":"Reported cost"}</small></div></div>
   <div className={styles.receiptSteps}>{r.selection?<><span><Search size={13}/> Discover {rank?"#"+rank:"· approved route"}</span><span><ScanLine size={13}/> Inspect · {usd(r.selection.inspected_price.amount.value)}</span></>:<span>Discovery metadata not recorded</span>}<span><Play size={13}/> {r.cache_hit?"Cached receipt":"Verified run"}</span></div>
   {!!candidates.length&&<details className={styles.receiptDetails}><summary>Tool selection · {candidates.length} candidates <ChevronDown size={13}/></summary><p>{r.selection?.query}</p><div className={styles.catalogue}>{candidates.map((c,j)=><div key={j} className={styles.catalogueRow}><span><strong translate="no">{c.provider}</strong><code translate="no">{c.endpoint}</code></span><small className={c.provider===r.provider&&c.endpoint===r.endpoint?styles.selectedTool:undefined}>{c.provider===r.provider&&c.endpoint===r.endpoint?"Selected":c.free?"Free":"Not confirmed free"}</small></div>)}</div></details>}
   {r.run_id&&<div className={styles.receiptId}><div><small>Run ID</small><code translate="no">{r.run_id}</code>{r.completed_at&&<time dateTime={r.completed_at}>{r.completed_at}</time>}</div><button type="button" aria-label={copied?"Run ID copied":"Copy run ID"} onClick={copy}>{copied?<Check size={15}/>:<Copy size={15}/>}</button><span className="sr-only" aria-live="polite">{copied?"Run ID copied":""}</span></div>}
 </div>
}
export function ReceiptTrail({receipts}:{receipts:Receipt[]}){
 const totals=receiptTotals(receipts);
 if(!receipts.length)return <div className={styles.receiptEmpty}>No Monid executions recorded for this scenario.</div>;
 return <div className={styles.receiptTrail}><div className={styles.receiptSummary}><div><strong>{totals.unique} recorded run{totals.unique===1?"":"s"}</strong><small>{totals.cached?totals.cached+" cache returns · original costs retained":"Upstream receipts"}</small></div><div><strong>{usd(totals.recorded)}</strong><small>Unique recorded cost</small></div></div>{receipts.map((r,i)=><ReceiptRow r={r} key={(r.run_id??r.provider)+":"+i}/>)}</div>;
}

export function EvidenceAuditView(){
  const {audit,select}=useContext(AuditContext);
  if(!audit)return null;
  const {selected,checks,receipts,candidates}=audit;
  const differences=sourceDifferences(selected,candidates);
  return <section className={styles.audit}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Evidence trail</span><h2>How did we get here?</h2></div><ShieldCheck size={22}/></div>
    <div className={styles.auditNumbers}><div><strong>{checks.length||1}</strong><small>Sources inspected</small></div><div><strong>{candidates.length}</strong><small>Distinct datasets</small></div><div><strong>${receiptTotals(receipts).recorded.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:6})}</strong><small>Unique recorded cost</small></div></div>
    <div className={styles.sourceSelected}><CheckCircle2 size={17}/><div><strong>Selected evidence</strong><a href={selected.url} target="_blank" rel="noopener noreferrer">{selected.title||new URL(selected.url).hostname} <ExternalLink size={12}/></a><small>Table {selected.table} · confirmed by you</small></div></div>
    {selected.corroborating?.length? <div className={styles.auditNotice}><strong>Matching extracted values</strong><p>These pages returned identical table values. They may copy the same data, so this is not independent verification.</p>{selected.corroborating.map(c=><a key={c.url} href={c.url} target="_blank" rel="noopener noreferrer">{c.title||new URL(c.url).hostname} <ExternalLink size={12}/></a>)}</div>:null}
    {differences.length>0&&<div className={styles.auditNotice}><strong><GitCompareArrows size={16}/> Potential source disagreement</strong><p>Other sources have matching table dimensions but different values. Verify the service, dates and scope before comparing.</p>{differences.map(c=><div key={c.url+":"+c.table} className={styles.auditAlternative}><a href={c.url} target="_blank" rel="noopener noreferrer">{c.title||new URL(c.url).hostname}</a><button onClick={()=>select(c)}>Use these values</button></div>)}</div>}
    {!!checks.length&&<details><summary>Source inspection results</summary>{checks.map(c=><div className={styles.auditCheck} key={c.url}><a href={c.url} target="_blank" rel="noopener noreferrer">{new URL(c.url).hostname}</a><small>{c.detail}</small></div>)}</details>}
    <details open><summary>Monid execution receipts</summary><ReceiptTrail receipts={receipts}/></details>
    <p className={styles.tableNote}>No source is automatically presumed true. Calculations use only the selected extracted values.</p>
  </section>
}
