"use client";
import { Check, Circle, LoaderCircle, Minus, ScanLine } from "lucide-react";
import styles from "./trace.module.css";

export type TraceState = "done"|"active"|"pending"|"review"|"skipped";
export type TraceStep = {label:string; description?:string; state:TraceState};
export default function Trace({steps,label="Investigation progress"}:{steps:TraceStep[];label?:string}){
 return <ol className={styles.trace} aria-label={label}>
  {steps.map(s=><li className={styles[s.state]} key={s.label} aria-current={s.state==="active"||s.state==="review"?"step":undefined}>
   <span className={styles.icon} aria-hidden="true">{s.state==="done"?<Check size={15}/>:s.state==="active"?<LoaderCircle size={15} className={styles.spin}/>:s.state==="review"?<ScanLine size={15}/>:s.state==="skipped"?<Minus size={15}/>:<Circle size={12}/>}</span>
   <div><strong>{s.label}</strong><small>{s.description||({done:"Complete",active:"In progress",pending:"Waiting",review:"Your confirmation",skipped:"Not needed"}[s.state])}</small></div>
  </li>)}
 </ol>
}
