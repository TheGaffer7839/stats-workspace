"use client";
import { useState } from "react";
import { Braces, ChevronDown, Copy, Check, Layers3, LoaderCircle } from "lucide-react";
import styles from "./layout-details.module.css";

/** `quiet`: a one-line "How this answer was laid out" toggle instead of the full box, so the answer reads first. */
export default function LayoutDetails({program, streaming, status, quiet=false}:{program:string;streaming:boolean;status:string;quiet?:boolean}){
 const [copy,setCopy]=useState("");
 return <details className={quiet?`${styles.details} ${styles.quiet}`:styles.details}>
  {quiet?<summary><Layers3 size={12}/><span>How this answer was laid out</span><span className={styles.state}>{streaming?<><LoaderCircle className={styles.spin} size={11}/> Composing…</>:status}</span><ChevronDown className={styles.chevron} size={12}/></summary>:<summary><span className={styles.mark}><Layers3 size={16}/></span><strong>OpenUI workspace</strong><span className={styles.state}>{streaming?<><LoaderCircle className={styles.spin} size={12}/> Composing…</>:status}</span><ChevronDown className={styles.chevron} size={15}/></summary>}
  <div className={styles.content}>
   <p>OpenUI composes the instruments below. Their values and interactions come from the tested calculation engine.</p>
   <div className={styles.codeHead}><span><Braces size={14}/> Rendered OpenUI Lang</span><button type="button" onClick={async()=>{try{await navigator.clipboard.writeText(program);setCopy("Copied")}catch{setCopy("Copy unavailable")}}}>{copy==="Copied"?<Check size={14}/>:<Copy size={14}/>} {copy||"Copy"}</button></div>
   <pre><code>{program}</code></pre>
  </div>
 </details>
}
