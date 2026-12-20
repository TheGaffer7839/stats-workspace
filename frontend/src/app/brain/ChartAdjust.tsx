"use client";
import {useState, type ReactNode} from "react";
import {motion} from "framer-motion";
import {CompareControl, CutoffControl, Row, TypedTweak} from "./AdjustAnswer";
import type {AdjustStep} from "@/lib/adjustAnswer";
import type {Measure} from "./observations";
import styles from "./adjust.module.css";

import {PickMark, ExactValues} from "./PickMark";

export default function ChartAdjust({measures, children}: {measures: Measure[]; children?: ReactNode}) {
  const [index,setIndex] = useState(0);
  const [pick,setPick] = useState("");
  const [open,setOpen] = useState(false);
  const [cut,setCut] = useState<AdjustStep>();
  const [pair,setPair] = useState<string[]>();
  const [order,setOrder] = useState<AdjustStep["direction"]>();
  const [reason,setReason] = useState("");
  const measure = measures[index] ?? measures[0];
  if (!measure || measures.length === 1 && measure.marks.length === 1 && children) return children;
  const {name, dimension, marks} = measure;
  const labels = marks.map(m => m.label);
  const values = marks.map(m => m.value);
  const min = Math.min(...values), max = Math.max(...values);
  const zero = Math.min(0,min);
  const scale = (n: number) => 100 * (n - zero) / (Math.max(max,0) - zero || 1);
  const rows = marks.filter(m => pair ? pair.includes(m.label) : !cut || (cut.op === ">=" ? m.value >= cut.value! : m.value <= cut.value!));
  if (order) rows.sort((a,b) => (order === "highest" ? -1 : 1) * (a.value - b.value));
  const reset = () => {setPair(undefined); setCut(undefined); setOrder(undefined); setReason(""); setPick("");};
  const choose = (label: string) => {
    if (!labels.includes(label)) {
      const match = measures.findIndex(m => m.marks.some(mark => mark.label === label));
      if (match < 0) return;
      reset(); setIndex(match);
    }
    setPick(label); setOpen(true); setReason("");
  };
  const compare = (s: AdjustStep) => {setPair(s.values); setCut(undefined); setReason("");};
  const filter = (s: AdjustStep) => {setPair(undefined); setCut(s); setReason("");};
  const sort = (d: AdjustStep["direction"]) => {setOrder(d); setReason("");};
  const typed = (text: string) => {
    const t = text.trim().toLowerCase().replace("≥",">=").replace("≤","<=");
    if (t === "reset") return reset();
    if (/^(highest|lowest)( first)?$/.test(t)) return sort(t.startsWith("highest") ? "highest" : "lowest");
    const bound = t.match(/^(>=|<=|at least|at most)\s*(-?\d+(?:\.\d+)?)$/);
    if (bound) {
      const value = Number(bound[2]);
      if (value < min || value > max) return setReason("Choose a value between " + min + " and " + max + ".");
      return filter({kind:"cutoff",value,op:["at least",">="].includes(bound[1]) ? ">=" : "<="});
    }
    const names = t.replace(/^compare /,"").split(/ (?:with|vs|and) /).map(x => labels.find(l => l.toLowerCase() === x));
    if (names.length === 2 && names[0] && names[1] && names[0] !== names[1]) {
      choose(names[0]); return compare({kind:"compare",values:[names[0],names[1]]});
    }
    setReason("This view supports highest or lowest first, a cutoff (≥ or ≤), or two listed labels separated by vs.");
  };
  const adjusted = Boolean(index || order || cut || pair);
  return <section className={styles.lens}>
    {!adjusted && children ? <PickMark.Provider value={choose}>
      <ExactValues.Provider value={new Map(marks.map(m => [m.label,m.display]))}>{children}</ExactValues.Provider>
    </PickMark.Provider> : <>
      <header aria-live="polite"><b>{name}</b><output>{rows.length} / {marks.length}</output></header>
      <div className={styles.marks}>
        {rows.map(m => <motion.button layout="position" transition={{duration:.35}} key={m.label} type="button"
          aria-pressed={pick === m.label} title={m.label + " · " + m.display} onClick={() => choose(m.label)}>
          <span>{m.label}</span><i><i style={{left:scale(Math.min(0,m.value))+"%",width:Math.abs(scale(m.value)-scale(0))+"%"}}/></i>
          <output>{m.display === String(m.value) ? m.value.toLocaleString("en-US",{maximumSignificantDigits:7}) : m.display}</output>
        </motion.button>)}
      </div>
    </>}
    {(marks.length > 1 || measures.length > 1) && <div className={styles.adjust} data-open={open ? "yes" : "no"}>
      <button className={styles.toggle} type="button" aria-expanded={open} data-testid="adjust-toggle" onClick={() => setOpen(!open)}>
        {open ? "Hide adjustments" : "Would you like to adjust " + name + "?"}</button>
      {adjusted && <button type="button" className={styles.soft} onClick={reset}>Reset chart</button>}
      {open && <div className={styles.body} data-testid="adjust-panel">
        {measures.length > 1 && <Row title="Measure" kind="measure"><select aria-label="Measure" value={index}
          onChange={e => {reset(); setIndex(Number(e.target.value));}}>
          {measures.map((m,i) => <option key={m.name} value={i}>{m.name}</option>)}</select></Row>}
        {min < max && <CutoffControl key={name} busy={false} c={{kind:"cutoff",columns:[{column:name,label:name,min,max}]}} onStep={filter}/>}
        <CompareControl key={name+"-pair"} busy={false} c={{kind:"compare",column:dimension,label:dimension,values:labels}}
          pick={pick} onPick={choose} onStep={compare}/>
        <Row title="Order" kind="direction">{(["highest","lowest"] as const).map(d =>
          <button type="button" key={d} className={styles.pill} aria-pressed={order===d} onClick={() => sort(d)}>
            {d==="highest" ? "Highest first" : "Lowest first"}</button>)}</Row>
        <TypedTweak busy={false} onSubmit={typed}/>
        {reason && <p role="alert" className={styles.error}>{reason}</p>}
        <p className={styles.small}>Chart only · Tests use the original rows.</p>
      </div>}
    </div>}
  </section>;
}
