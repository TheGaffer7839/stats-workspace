"use client";

import {useState} from "react";
import {Activity, ArrowRight, BarChart3, Calculator, ChartScatter, ListOrdered, Rows3, SlidersHorizontal, TrendingUp} from "lucide-react";
import {ShapeView} from "@/components/advanced/ShapeViews";
import type {ViewData} from "@/lib/advanced";
import styles from "./quickChart.module.css";

type Tick = {label: string; v: number};
type ChartBase = {
  title:string; label:string; value:string;
  details:{label:string; value:string}[];
  table:{columns:string[]; rows:unknown[][]} | null;
};
type Scatter = {kind:"scatter"; x:string;y:string; xticks:Tick[];yticks:Tick[];
  fit:[number,number][];points:{label:string;x:number;y:number}[]};
export type ChartData = ChartBase & (
  | Scatter
  | {kind:"histogram"; low:string; high:string; bins:{label:string;count:number;height:number;highlight:boolean}[]}
  | {kind:"pair"|"bars"; view?:ViewData; bars:{label:string;display:string;zero:number;start:number;width:number;highlight:boolean}[]}
  | {kind:"line";view:ViewData}
  | {kind:"steps";steps:{name:string;value:string}[]}
  | {kind:"figure"}
);

const icons = {scatter:ChartScatter,histogram:BarChart3,line:TrendingUp,pair:Rows3,bars:ListOrdered,steps:Calculator,figure:Activity};

function Cloud({c}:{c:Scatter}) {
  const [selected,setSelected]=useState<number|null>(null);
  const active=selected===null ? null : c.points[selected];
  const scale=(ticks:Tick[],v:number)=>(v-ticks[0].v)/(ticks[ticks.length-1].v-ticks[0].v);
  const x=(v:number)=>72+scale(c.xticks,v)*500;
  const y=(v:number)=>208-scale(c.yticks,v)*188;
  return <div className={styles.cloud}>
    <div className={styles.axis}>{c.y}</div>
    <svg viewBox="0 0 620 240" role="img" aria-label={c.y+" against "+c.x} onPointerLeave={()=>setSelected(null)}>
      <defs><clipPath id="trend-frame"><rect x="72" y="20" width="500" height="188"/></clipPath></defs>
      {c.yticks.map(t=><g key={t.v}><path d={"M72 "+y(t.v)+"h500"}/><text x="63" y={y(t.v)+4} textAnchor="end">{t.label}</text></g>)}
      {c.xticks.map(t=><g key={t.v}><path d={"M"+x(t.v)+" 20v188"}/><text x={x(t.v)} y="231" textAnchor="middle">{t.label}</text></g>)}
      <line clipPath="url(#trend-frame)" x1={x(c.fit[0][0])} x2={x(c.fit[1][0])} y1={y(c.fit[0][1])} y2={y(c.fit[1][1])}/>
      {c.points.map((p,i)=><circle key={i} cx={x(p.x)} cy={y(p.y)} r={selected===i?7:4.5}
        onPointerEnter={()=>setSelected(i)} onClick={()=>setSelected(i)}><title>{p.label+" · "+p.x+" / "+p.y}</title></circle>)}
    </svg>
    <div className={styles.axis}>{c.x}</div>
    <div className={styles.hint}>{active ? active.label+" · "+active.x+" / "+active.y : "Point to a dot to inspect the pair"}</div>
  </div>;
}

function Plot({c}:{c:ChartData}) {
  if(c.kind==="scatter") return <Cloud c={c}/>;
  if(c.kind==="histogram") return <>
    <div className={styles.hist}>{c.bins.map(b=><div key={b.label} title={b.label+" · "+b.count} style={{height:b.height+"%"}} data-hot={b.highlight}><span>{b.count}</span></div>)}</div>
    <div className={styles.range}><span>{c.low}</span><b>Median interval</b><span>{c.high}</span></div>
  </>;
  if(c.kind==="steps") return <div className={styles.steps}>{c.steps.map((s,i)=><div key={i}><span>{s.name}</span><ArrowRight size={15}/><strong>{s.value}</strong></div>)}</div>;
  if(c.kind==="figure") return null;
  if(c.view) return <ShapeView data={c.view}/>;
  if(c.kind==="line") return null;
  return <div className={styles.bars}>{c.bars.map((b,i)=><div data-hot={b.highlight} key={i}>
    <span>{b.label}</span><div><em style={{left:b.zero+"%"}}/><i style={{left:b.start+"%",width:b.width+"%"}}/></div><strong>{b.display}</strong>
  </div>)}</div>;
}

export default function QuickChart({chart:c}:{chart:ChartData}) {
  const [detail,setDetail]=useState<"stats"|"rows"|null>(null);
  const Icon=icons[c.kind];
  return <section aria-label="Answer chart" className={styles.wrap} data-chart={c.kind}>
    <header><div><Icon size={19}/>{c.title}</div><div><small>{c.label}</small><strong>{c.value}</strong></div></header>
    <Plot c={c}/>
    <div className={styles.tools}><span>Go deeper</span>
      <button type="button" aria-expanded={detail==="stats"} onClick={()=>setDetail(detail==="stats"?null:"stats")}><SlidersHorizontal size={14}/>{c.kind==="steps"?"Check steps":c.kind==="figure"?"Source fields":"Key statistics"}</button>
      {c.table && <button type="button" aria-expanded={detail==="rows"} onClick={()=>setDetail(detail==="rows"?null:"rows")}><Rows3 size={14}/>View rows</button>}
    </div>
    {detail==="stats" && <dl className={styles.stats}>{c.details.map((v,i)=><div key={i}><dt>{v.label}</dt><dd>{v.value}</dd></div>)}</dl>}
    {detail==="rows" && c.table && <div className={styles.rows} tabIndex={0}>
      <table><thead><tr>{c.table.columns.map((k,i)=><th key={i}>{k}</th>)}</tr></thead>
      <tbody>{c.table.rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{String(v??"—")}</td>)}</tr>)}</tbody></table>
    </div>}
  </section>;
}
