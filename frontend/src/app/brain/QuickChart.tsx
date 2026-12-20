"use client";

import {PickMark, ExactValues} from "./PickMark";
import {Component, useState, useContext} from "react";
import {Activity, ArrowRight, BarChart3, Calculator, ChartPie, ChartScatter, ListOrdered, Rows3, SlidersHorizontal, TrendingUp} from "lucide-react";
import {ShapeView} from "@/components/advanced/ShapeViews";
import type {ViewData} from "@/lib/advanced";
import {headlineValue} from "@/lib/figureLabels";
import styles from "./quickChart.module.css";

type Track = {label:string;last:string;points:{x:number;y:number;display:string}[]};
type Timeline = {kind:"lines"|"multiples"|"area"; series:Track[];times:string[];low:string;high:string};
type Segment = {label:string;display:string};
type Extra =
  | Timeline
  | {kind:"stacked";stacks:{label:string;parts:(Segment & {height:number})[]}[]}
  | {kind:"donut";slices:(Segment & {value:number;offset:number})[]}
  | {kind:"box";marks:(Segment & {position:number})[]}
  | {kind:"map";regions:{path:string;label?:string;display?:string;band?:number}[];coverage:string;low:string;high:string};

const colors = ["var(--bp-accent)", "var(--bp-ink)", "var(--bp-bright)", "#667788", "#155280", "#88afcb", "#394957", "#bad1e2"];
const shades=["#e1effb","#a6cff1","#569ddd","var(--bp-accent)","var(--bp-deep)"];
const names={scatter:"Scatter + fit",points:"Scatter",histogram:"Histogram",box:"Box plot",pair:"Paired bars",bars:"Bars",dots:"Dot plot",line:"Line",steps:"Steps",figure:"Big number",map:"Map",donut:"Pie",lines:"Lines",multiples:"Small multiples",stacked:"Stacked bars",area:"Area"};

function Legend({items}:{items:{label:string;display?:string}[]}) {
  return <div className={styles.legend}>{items.map((v,i)=><span key={i}><i style={{background:colors[i]}}/>{v.label} <b>{v.display}</b></span>)}</div>;
}

function Trends({c}:{c:Timeline}) {
  const choose=useContext(PickMark);
  const [selected, select]=useState("");
  const panels=c.kind==="multiples"?c.series.map(s=>[s]):[c.series];
  return <><div className={styles.grid} data-small={panels.length>1}>
    {panels.map((tracks,i)=><div key={i}>
      {panels.length>1&&<div className={styles.range}><b>{tracks[0].label}</b><strong>{tracks[0].last}</strong></div>}
      <div className={styles.trend}><div><span>{c.high}</span><span>{c.low}</span></div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={tracks.map(s=>s.label).join(", ")}>
        {tracks.map((s,j)=>{
          const d=s.points.map(p=>p.x+","+p.y).join(" ");
          return <g key={j}>
            {c.kind==="area"&&<polygon points={"0,100 "+d+" 100,100"} fill="var(--bp-wash)"/>}
            <polyline points={d} stroke={colors[i+j]} vectorEffect="non-scaling-stroke" strokeWidth="2.6" fill="none"/>
            {s.points.map((p,k)=><line key={k} onClick={()=>{select(s.label+c.times[k]);choose(c.times[k]);}} style={{cursor:"pointer"}} x1={p.x} x2={p.x} y1={p.y} y2={p.y+.01} strokeLinecap="round" stroke={colors[i+j]} strokeWidth={selected===s.label+c.times[k]?11:6} vectorEffect="non-scaling-stroke"><title>{s.label+" · "+c.times[k]+" · "+p.display}</title></line>)}
          </g>})}
      </svg></div>
      <div className={styles.range}><span>{c.times[0]}</span><span>{c.times.at(-1)}</span></div>
    </div>)}
  </div>{c.kind==="lines"&&<Legend items={c.series}/>}</>;
}

function Special({c}:{c:Extra}) {
  if(c.kind==="map") return <>
    <svg className={styles.map} viewBox="0 0 1080 440" role="img" aria-label="Country values grouped by rank">
      {c.regions.map((r,i)=><path key={i} d={r.path} fill={r.band===undefined?"#e2e5ed":shades[r.band]} fillRule="evenodd">
        <title>{r.label?r.label+" · "+r.display:"No mapped observation"}</title>
      </path>)}
    </svg>
    <div className={styles.range}>{c.low}<div>{shades.map(s=><i key={s} style={{background:s}}/>)}</div>{c.high}</div>
    <div className={styles.hint}>{c.coverage} · Ranked fifths · Natural Earth</div>
  </>;
  if(c.kind==="box") return <>
    <div className={styles.box}><div style={{left:c.marks[1].position+"%",right:100-c.marks[3].position+"%"}}/>
      {c.marks.map((m,i)=><i key={i} style={{left:m.position+"%"}} title={m.label+" "+m.display}/>)}</div>
    <div className={styles.range}>{c.marks.map((m,i)=><span key={i}>{m.label}<br/><strong>{m.display}</strong></span>)}</div>
  </>;
  if(c.kind==="donut") {
    return <div className={styles.ring}><svg viewBox="0 0 110 110" aria-label="Percentage breakdown" role="img">
      {c.slices.map((s,i)=>{
        return <circle key={i} cx="55" cy="55" r="42" fill="none" strokeWidth="22" stroke={colors[i]} pathLength="100" strokeDasharray={s.value+" 100"} strokeDashoffset={-s.offset}><title>{s.label+" "+s.display}</title></circle>
      })}</svg><Legend items={c.slices}/></div>
  }
  if(c.kind==="stacked") return <>
    <div className={styles.stack}>{c.stacks.map((s,i)=><div key={i}>
      <div>{s.parts.map((p,j)=><span key={j} style={{background:colors[j],height:p.height+"%"}} title={p.label+" "+p.display}>{p.height>=13?p.display:""}</span>)}</div>
      {s.label}</div>)}</div>
    <Legend items={c.stacks[0].parts.map(p=>({label:p.label}))}/>
  </>;
  return <Trends c={c}/>;
}

type Tick = {label: string; v: number};
type ChartBase = {
  title:string; label:string; value:string;
  details:{label:string; value:string}[];
  table:{columns:string[]; rows:unknown[][]} | null;
};
type Scatter = {kind:"scatter"|"points"; x:string;y:string; xticks:Tick[];yticks:Tick[];
  fit:[number,number][];points:{label:string;x:number;y:number}[]};
type Display = {why:string} & (
  | Extra
  | Scatter
  | {kind:"histogram"; low:string; high:string; bins:{label:string;count:number;height:number;highlight:boolean}[]}
  | {kind:"pair"|"bars"|"dots"; view?:ViewData; bars:{label:string;display:string;zero:number;start:number;width:number;highlight:boolean}[]}
  | {kind:"line";view:ViewData}
  | {kind:"steps";steps:{name:string;value:string}[]}
  | {kind:"figure"}
);

export type ChartData = ChartBase & Display & {alternatives?:Display[]};

const icons = {map:Activity,donut:ChartPie,points:ChartScatter,dots:ListOrdered,lines:TrendingUp,multiples:TrendingUp,area:TrendingUp,stacked:BarChart3,box:BarChart3,scatter:ChartScatter,histogram:BarChart3,line:TrendingUp,pair:Rows3,bars:BarChart3,steps:Calculator,figure:Activity};

function Cloud({c}:{c:Scatter}) {
  const choose=useContext(PickMark);
  const [pinned,pin]=useState<number|null>(null);
  const [selected,setSelected]=useState<number|null>(null);
  const active=selected===null ? null : c.points[selected];
  const scale=(ticks:Tick[],v:number)=>(v-ticks[0].v)/(ticks[ticks.length-1].v-ticks[0].v);
  const x=(v:number)=>72+scale(c.xticks,v)*500;
  const y=(v:number)=>208-scale(c.yticks,v)*188;
  return <div className={styles.cloud}>
    <div className={styles.axis}>{c.y}</div>
    <svg viewBox="0 0 620 240" role="img" aria-label={c.y+" against "+c.x} onPointerLeave={()=>setSelected(pinned)}>
      <defs><clipPath id="trend-frame"><rect x="72" y="20" width="500" height="188"/></clipPath></defs>
      {c.yticks.map(t=><g key={t.v}><path d={"M72 "+y(t.v)+"h500"}/><text x="63" y={y(t.v)+4} textAnchor="end">{t.label}</text></g>)}
      {c.xticks.map(t=><g key={t.v}><path d={"M"+x(t.v)+" 20v188"}/><text x={x(t.v)} y="231" textAnchor="middle">{t.label}</text></g>)}
      {c.kind==="scatter" && <line clipPath="url(#trend-frame)" x1={x(c.fit[0][0])} x2={x(c.fit[1][0])} y1={y(c.fit[0][1])} y2={y(c.fit[1][1])}/>}
      {c.points.map((p,i)=><circle key={i} cx={x(p.x)} cy={y(p.y)} r={selected===i?7:4.5}
        onPointerEnter={()=>setSelected(i)} onClick={()=>{pin(i);setSelected(i);choose(p.label)}}><title>{p.label+" · "+p.x+" / "+p.y}</title></circle>)}
    </svg>
    <div className={styles.axis}>{c.x}</div>
    <div className={styles.hint}>{active ? active.label+" · "+active.x+" / "+active.y : "Point to a dot to inspect the pair"}</div>
  </div>;
}

function Plot({c}:{c:Display}) {
  const choose=useContext(PickMark);
  const [picked,setPicked]=useState("");
  const exact=useContext(ExactValues);
  const interactive = (label:string, value:string) => ({
    title:label+" · "+(exact.get(label) ?? value), role:"button", tabIndex:0, "aria-pressed":picked===label,
    onClick:()=>{setPicked(label);choose(label);},
    onKeyDown:(e:React.KeyboardEvent)=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();setPicked(label);choose(label);}},
  });
  if("points" in c && "fit" in c) return <Cloud c={c}/>;
  if(c.kind==="histogram") return <>
    <div className={styles.hist}>{c.bins.map((b,i)=><div key={i} {...interactive(b.label,String(b.count))} style={{height:b.height+"%"}} data-hot={b.highlight}><span>{b.count}</span></div>)}</div>
    <div className={styles.range}><span>{c.low}</span><b>Median interval</b><span>{c.high}</span></div>
  </>;
  if(c.kind==="steps") return <div className={styles.steps}>{c.steps.map((s,i)=><div key={i}><span>{s.name}</span><ArrowRight size={15}/><strong>{s.value}</strong></div>)}</div>;
  if(c.kind==="figure") return null;
  if(!("view" in c) && !("bars" in c)) return <Special c={c}/>;
  if(c.view && !("bars" in c && c.bars?.length)) return <ShapeView data={c.view}/>;
  if(c.kind==="line") return null;
  return <div className={styles.bars} data-dots={c.kind==="dots"}>{c.bars.map((b,i)=><div key={i} {...interactive(b.label,b.display)} data-hot={b.highlight}>
    <span>{b.label}</span><div><em style={{left:b.zero+"%"}}/><i style={{left:(c.kind==="dots" && b.start===b.zero ? b.start+b.width : b.start)+"%",width:b.width+"%"}}/></div><strong>{b.display}</strong>
  </div>)}</div>;
}

// A presentation failure must never unmount the answer or its sources.
class ChartBoundary extends Component<{chart:ChartData}, {failed:boolean}> {
  state = {failed:false};
  static getDerivedStateFromError() { return {failed:true}; }
  render() {
    return this.state.failed ? null : <ChartBody chart={this.props.chart}/>;
  }
}

export default function QuickChart({chart}:{chart:ChartData}) {
  return <ChartBoundary key={chart.kind+chart.title+chart.value} chart={chart}/>;
}

function ChartBody({chart:c}:{chart:ChartData}) {
  const [detail,setDetail]=useState<"stats"|"rows"|null>(null);
  const [index,setIndex]=useState(0);
  const choices=[c,...(c.alternatives??[])];
  const plot=choices[index]??c;
  const Icon=icons[plot.kind];
  return <section aria-label="Answer chart" className={styles.wrap} data-chart={plot.kind}>
    <header><div><Icon size={19}/>{c.title}</div>{headlineValue(c.value) && <div><small>{c.label}</small><strong>{headlineValue(c.value)}</strong></div>}</header>
    <div className={styles.why}>
      {choices.length>1?<div className={styles.kinds} role="group" aria-label="Chart type">
        {choices.map((p,i)=>{const K=icons[p.kind];return <button key={p.kind+i} type="button" aria-pressed={i===index} onClick={()=>setIndex(i)}><K size={14}/>{names[p.kind]}</button>;})}
      </div>:<b>{names[plot.kind]}</b>}
      <span aria-live="polite">{plot.why}</span>
    </div>
    <div key={plot.kind} className={styles.draw}><Plot c={plot}/></div>
    <div className={styles.tools}><span>Go deeper</span>
      {c.details.length > 0 && <button type="button" aria-expanded={detail==="stats"} onClick={()=>setDetail(detail==="stats"?null:"stats")}><SlidersHorizontal size={14}/>{c.kind==="steps"?"Check steps":c.kind==="figure"?"Source fields":"Key statistics"}</button>}
      {c.table && <button type="button" aria-expanded={detail==="rows"} onClick={()=>setDetail(detail==="rows"?null:"rows")}><Rows3 size={14}/>View rows</button>}
    </div>
    {detail==="stats" && <dl className={styles.stats}>{c.details.map((v,i)=><div key={i}><dt>{v.label}</dt><dd>{v.value}</dd></div>)}</dl>}
    {detail==="rows" && c.table && <div className={styles.rows} tabIndex={0}>
      <table><thead><tr>{c.table.columns.map((k,i)=><th key={i}>{k}</th>)}</tr></thead>
      <tbody>{c.table.rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{String(v??"—")}</td>)}</tr>)}</tbody></table>
    </div>}
  </section>;
}
