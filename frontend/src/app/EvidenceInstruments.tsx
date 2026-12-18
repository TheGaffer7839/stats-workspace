"use client";
import { createContext, useContext } from "react";
import { CheckCircle2, ExternalLink, Search, ScanLine, Play, GitCompareArrows, ShieldCheck } from "lucide-react";
import { sourceDifferences, type Candidate, type SourceCheck } from "./source-discovery";
import styles from "./investigation.module.css";

export type Receipt = {provider:string; endpoint:string; reported_cost:{value:number}; completed_at?:string; run_id?:string; cache_hit?:boolean; selection?:{query?:string;discovery_rank:number|null;inspected_price:{amount:{value:number;currency:string}};considered?:{provider:string;endpoint:string;free:boolean}[]}};
export type Audit = {selected:Candidate; candidates:Candidate[]; checks:SourceCheck[]; receipts:Receipt[]};
export const AuditContext=createContext<{audit:Audit|null; select:(candidate:Candidate)=>void}>({audit:null,select:()=>{}});
export function ReceiptTrail({receipts}:{receipts:Receipt[]}){
  return <div className={styles.receiptTrail}>{receipts.map((r,i)=><div className={styles.receiptEntry} key={i}>
    <div className={styles.cardHeader}><strong>{r.provider} <code>{r.endpoint}</code></strong><span className={styles.receiptCost}>USD {r.reported_cost.value.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:6})}</span></div>
    <div className={styles.receiptSteps}><span><Search size={13}/> Discover {r.selection?.discovery_rank? "#"+r.selection.discovery_rank:"· approved route"}</span><span><ScanLine size={13}/> Inspect · USD {r.selection?.inspected_price.amount.value??"—"}</span><span><Play size={13}/> {r.cache_hit?"Cached run":"Run verified"}</span></div>
    {r.selection?.considered?.length? <details><summary>{r.selection.considered.length} catalog candidates</summary><p>{r.selection.query}</p><ul>{r.selection.considered.map((c,j)=><li key={j}>{c.provider} {c.endpoint} · {c.free?"free":"not confirmed free"}</li>)}</ul></details>:null}
    {r.run_id&&<small>Run {r.run_id}{r.completed_at?" · "+r.completed_at:""}</small>}
  </div>)}</div>;
}

export function EvidenceAuditView(){
  const {audit,select}=useContext(AuditContext);
  if(!audit)return null;
  const {selected,checks,receipts,candidates}=audit;
  const differences=sourceDifferences(selected,candidates);
  return <section className={styles.audit}>
    <div className={styles.cardHeader}><div><span className={styles.eyebrow}>Evidence trail</span><h2>How did we get here?</h2></div><ShieldCheck size={22}/></div>
    <div className={styles.auditNumbers}><div><strong>{checks.length||1}</strong><small>Sources inspected</small></div><div><strong>{candidates.length}</strong><small>Distinct datasets</small></div><div><strong>${receipts.reduce((sum,r)=>sum+r.reported_cost.value,0).toFixed(2)}</strong><small>Monid reported cost</small></div></div>
    <div className={styles.sourceSelected}><CheckCircle2 size={17}/><div><strong>Selected evidence</strong><a href={selected.url} target="_blank" rel="noopener noreferrer">{selected.title||new URL(selected.url).hostname} <ExternalLink size={12}/></a><small>Table {selected.table} · confirmed by you</small></div></div>
    {selected.corroborating?.length? <div className={styles.auditNotice}><strong>Matching extracted values</strong><p>These pages returned identical table values. They may copy the same data, so this is not independent verification.</p>{selected.corroborating.map(c=><a key={c.url} href={c.url} target="_blank" rel="noopener noreferrer">{c.title||new URL(c.url).hostname} <ExternalLink size={12}/></a>)}</div>:null}
    {differences.length>0&&<div className={styles.auditNotice}><strong><GitCompareArrows size={16}/> Potential source disagreement</strong><p>Other sources have matching table dimensions but different values. Verify the service, dates and scope before comparing.</p>{differences.map(c=><div key={c.url+":"+c.table} className={styles.auditAlternative}><a href={c.url} target="_blank" rel="noopener noreferrer">{c.title||new URL(c.url).hostname}</a><button onClick={()=>select(c)}>Use these values</button></div>)}</div>}
    {!!checks.length&&<details><summary>Source inspection results</summary>{checks.map(c=><div className={styles.auditCheck} key={c.url}><a href={c.url} target="_blank" rel="noopener noreferrer">{new URL(c.url).hostname}</a><small>{c.detail}</small></div>)}</details>}
    <details open><summary>Monid execution receipts</summary><ReceiptTrail receipts={receipts}/></details>
    <p className={styles.tableNote}>No source is automatically presumed true. Calculations use only the selected extracted values.</p>
  </section>
}
