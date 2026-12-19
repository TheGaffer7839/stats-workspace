"use client";
// "Tweak it": the Adjust panel under a Start answer. Controls come from the real columns behind
// THIS answer (server-side, from the partner's Adjust logic); each change is a step, Python
// recomputes the sentence, undo drops the last step. Calculations let the person edit their numbers.
import {useEffect, useMemo, useRef, useState} from "react";
import {Check, LoaderCircle, RotateCcw, SlidersHorizontal, Undo2, X} from "lucide-react";
import type {BrainAnswer, Next, Reading} from "@/lib/brain";
import {adjustApi, type AdjustResult, type AdjustStep, type CalcRef, type Control, type TableView} from "@/lib/adjustAnswer";
import styles from "./adjust.module.css";

export interface AdjustedView {line: string; table: TableView | null; labels: string[]; note?: string | null; missing?: boolean; chart?: import("./QuickChart").ChartData | null}
type Answered = Extract<BrainAnswer, {status: "answered"}>;

export function hasAdjust(answer: Answered): boolean {
  const calc = (answer as {adjust?: CalcRef | null}).adjust;
  return Boolean(answer.next || (calc && calc.inputs.length));
}

export default function AdjustAnswer({question, reading, answer, onView}: {
  question: string; reading: Reading | null; answer: Answered; onView: (v: AdjustedView | null) => void;
}) {
  const calc = (answer as {adjust?: CalcRef | null}).adjust ?? null;
  const [open, setOpen] = useState(false);
  return <section className={styles.adjust} data-open={open ? "yes" : "no"} aria-label="Adjust this answer">
    <button type="button" className={styles.toggle} aria-expanded={open} onClick={() => setOpen(o => !o)}
      data-testid="adjust-toggle">
      <SlidersHorizontal size={14}/> {open ? "Hide adjustments" : "Tweak it"}
    </button>
    {open && (calc && calc.inputs.length
      ? <CalcPanel calc={calc} onView={onView}/>
      : answer.next && reading ? <DataPanel question={question} reading={reading} line={answer.line} next={answer.next}
          onView={onView}/> : null)}
  </section>;
}

// ---------------------------------------------------------------------------
// Data answers
// ---------------------------------------------------------------------------

function DataPanel({question, reading, line, next, onView}: {
  question: string; reading: Reading; line: string; next: Next; onView: (v: AdjustedView | null) => void;
}) {
  const [id, setId] = useState<string | null>(null);
  const [columns, setColumns] = useState<number | null>(null);
  const [steps, setSteps] = useState<AdjustStep[]>([]);
  const [results, setResults] = useState<AdjustResult[]>([]);   // results[i] = after the first i steps
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    adjustApi.open(question, reading, line, next).then(r => {
      setId(r.adjust_id); setResults([r]);
      adjustApi.columns(r.dataset_id).then(c => setColumns(c.columns.length)).catch(() => {});
    }).catch(e => setError(e instanceof Error ? e.message : "Could not load the data behind this answer."))
      .finally(() => setBusy(false));
  }, [question, reading, line, next]);

  const current = results[results.length - 1];
  const controls = current && current.status !== "unusable" ? current.controls : [];

  async function push(step: AdjustStep) {
    if (!id) return;
    setBusy(true); setError("");
    try {
      const nextSteps = [...steps, step];
      const r = await adjustApi.apply(id, nextSteps);
      if (r.status === "unusable") { setError(r.message); return; }
      setSteps(nextSteps); setResults(rs => [...rs, r]); show(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That change did not work.");
    } finally { setBusy(false); }
  }
  function show(r: AdjustResult | undefined, reset = false) {
    if (!r || r.status === "unusable" || reset) { onView(null); return; }
    onView({line: r.line, table: r.status === "answered" ? r.table : null, labels: r.labels,
      note: r.status === "answered" ? r.note : null, missing: r.status === "missing"});
  }
  function undo() {
    const rs = results.slice(0, -1);
    setSteps(s => s.slice(0, -1)); setResults(rs); setError("");
    show(rs[rs.length - 1], rs.length === 1);
  }
  function reset() {
    setSteps([]); setResults(rs => rs.slice(0, 1)); setError(""); onView(null);
  }
  async function typed(text: string) {
    if (!id) return;
    setBusy(true); setError("");
    try {
      const r = await adjustApi.text(id, steps, text);
      if (r.status === "unusable") { setError(r.message); setBusy(false); return; }
      setBusy(false);
      await push(r.step);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not read that tweak."); setBusy(false);
    }
  }

  if (!id && busy) return <p className={styles.loading}><LoaderCircle className={styles.spin} size={14}/> Reading the data behind this answer…</p>;
  if (!id) return <p className={styles.error} role="alert">{error || "This answer cannot be adjusted."}</p>;
  const labels = current && current.status !== "unusable" ? current.labels : [];
  return <div className={styles.body} data-testid="adjust-panel" aria-busy={busy}>
    {steps.length > 0 && <div className={styles.trail}>
      {labels.map((l, i) => <span key={i} className={styles.applied}><Check size={11}/> {l}</span>)}
      <button type="button" className={styles.soft} onClick={undo} disabled={busy} data-testid="adjust-undo"><Undo2 size={13}/> Undo</button>
      <button type="button" className={styles.soft} onClick={reset} disabled={busy}><RotateCcw size={13}/> Reset</button>
    </div>}
    <div className={styles.grid}>
      {controls.map(c => <ControlRow key={c.kind} control={c} busy={busy} steps={steps} onStep={push}/>)}
    </div>
    <TypedTweak busy={busy} onSubmit={typed}/>
    {error && <p className={styles.error} role="alert">{error}</p>}
    <p className={styles.small}>
      {busy ? <><LoaderCircle className={styles.spin} size={12}/> Recomputing in Python…</> :
        <>Every change reruns on the {current && current.status !== "unusable" ? `${current.rows} rows` : "rows"} behind this answer
          {columns ? ` (${columns} columns)` : ""}; numbers are computed, never typed in.</>}
    </p>
  </div>;
}

function ControlRow({control, busy, steps, onStep}: {
  control: Control; busy: boolean; steps: AdjustStep[]; onStep: (s: AdjustStep) => void;
}) {
  switch (control.kind) {
    case "window": return <WindowControl c={control} busy={busy} steps={steps} onStep={onStep}/>;
    case "filter": return <FilterControl c={control} busy={busy} onStep={onStep}/>;
    case "cutoff": return <CutoffControl c={control} busy={busy} onStep={onStep}/>;
    case "measure": return <Row title="Measure" kind="measure">
      <span className={styles.current}>{control.current_label}</span>
      {control.columns.map(m => <button key={m.column} type="button" className={styles.pill} disabled={busy}
        onClick={() => onStep({kind: "measure", column: m.column})}>{m.label}</button>)}
    </Row>;
    case "group": return <GroupControl c={control} busy={busy} onStep={onStep}/>;
    case "compare": return <CompareControl c={control} busy={busy} onStep={onStep}/>;
    case "direction": return <Row title="Order" kind="direction">
      {(["highest", "lowest"] as const).map(d => <button key={d} type="button" className={styles.pill} disabled={busy}
        onClick={() => onStep({kind: "direction", direction: d})}>{d === "highest" ? "Highest first" : "Lowest first"}</button>)}
    </Row>;
  }
}

function Row({title, kind, children}: {title: string; kind: string; children: React.ReactNode}) {
  return <div className={styles.row} data-control={kind}><span className={styles.rowTitle}>{title}</span><div className={styles.rowBody}>{children}</div></div>;
}

function WindowControl({c, busy, steps, onStep}: {c: Extract<Control, {kind: "window"}>; busy: boolean; steps: AdjustStep[];
  onStep: (s: AdjustStep) => void}) {
  const last = [...steps].reverse().find(s => s.kind === "window");
  const [start, setStart] = useState(last?.start ?? c.min);
  const [end, setEnd] = useState(last?.end ?? c.max);
  const years = c.axis === "year" ? c.values ?? [] : [];
  const ok = start <= end && (start !== c.min || end !== c.max || Boolean(last));
  return <Row title="Time window" kind="window">
    {c.axis === "year" ? <>
      <select aria-label="From" value={start} onChange={e => setStart(e.target.value)} disabled={busy}>
        {years.map(y => <option key={y}>{y}</option>)}</select>
      <span className={styles.to}>to</span>
      <select aria-label="To" value={end} onChange={e => setEnd(e.target.value)} disabled={busy}>
        {years.map(y => <option key={y}>{y}</option>)}</select>
    </> : <>
      <input type="date" aria-label="From" min={c.min} max={c.max} value={start} onChange={e => setStart(e.target.value)} disabled={busy}/>
      <span className={styles.to}>to</span>
      <input type="date" aria-label="To" min={c.min} max={c.max} value={end} onChange={e => setEnd(e.target.value)} disabled={busy}/>
    </>}
    <button type="button" className={styles.apply} disabled={busy || !ok}
      onClick={() => onStep({kind: "window", column: c.column, start, end})}>Apply</button>
  </Row>;
}

function FilterControl({c, busy, onStep}: {c: Extract<Control, {kind: "filter"}>; busy: boolean; onStep: (s: AdjustStep) => void}) {
  const [col, setCol] = useState(c.columns[0].column);
  const [picked, setPicked] = useState<string[]>([]);
  const column = c.columns.find(x => x.column === col) ?? c.columns[0];
  const toggle = (v: string) => setPicked(p => p.includes(v) ? p.filter(x => x !== v) : [...p, v]);
  return <Row title="Only some rows" kind="filter">
    {c.columns.length > 1 && <select aria-label="Column to filter" value={column.column} disabled={busy}
      onChange={e => {setCol(e.target.value); setPicked([]);}}>
      {c.columns.map(x => <option key={x.column} value={x.column}>{x.label}</option>)}</select>}
    {c.columns.length === 1 && <span className={styles.current}>{column.label}</span>}
    <div className={styles.values}>{column.values.map(v => <button key={v} type="button" disabled={busy}
      className={styles.value} data-on={picked.includes(v) ? "yes" : "no"} onClick={() => toggle(v)}>{v}</button>)}</div>
    <button type="button" className={styles.apply} disabled={busy || !picked.length || picked.length === column.values.length}
      onClick={() => {onStep({kind: "filter", column: column.column, keep: picked}); setPicked([]);}}>Keep these</button>
    <button type="button" className={styles.soft} disabled={busy || !picked.length || picked.length === column.values.length}
      onClick={() => {onStep({kind: "filter", column: column.column, drop: picked}); setPicked([]);}}>Leave out</button>
  </Row>;
}

function fmt(n: number) {
  return Math.abs(n) >= 1000 ? n.toLocaleString(undefined, {maximumFractionDigits: 0}) : String(+n.toPrecision(4));
}

function CutoffControl({c, busy, onStep}: {c: Extract<Control, {kind: "cutoff"}>; busy: boolean; onStep: (s: AdjustStep) => void}) {
  const [col, setCol] = useState(c.columns[0].column);
  const column = c.columns.find(x => x.column === col) ?? c.columns[0];
  const mid = useMemo(() => (column.min + column.max) / 2, [column]);
  const [op, setOp] = useState<">=" | "<=">(">=");
  const [value, setValue] = useState<string>(fmt(mid).replace(/,/g, ""));
  const n = Number(value);
  return <Row title="Cutoff" kind="cutoff">
    <select aria-label="Column to cut" value={column.column} disabled={busy}
      onChange={e => {setCol(e.target.value); const x = c.columns.find(y => y.column === e.target.value); if (x) setValue(fmt((x.min + x.max) / 2).replace(/,/g, ""));}}>
      {c.columns.map(x => <option key={x.column} value={x.column}>{x.label}</option>)}</select>
    <select aria-label="At least or at most" value={op} onChange={e => setOp(e.target.value as ">=" | "<=")} disabled={busy}>
      <option value=">=">at least</option><option value="<=">at most</option></select>
    <input className={styles.range} type="range" aria-label="Cutoff slider" min={column.min} max={column.max}
      step={(column.max - column.min) / 100 || 1} value={Number.isFinite(n) ? n : mid} disabled={busy}
      onChange={e => setValue(String(+Number(e.target.value).toPrecision(4)))}/>
    <input className={styles.number} type="number" aria-label="Cutoff value" value={value} disabled={busy}
      onChange={e => setValue(e.target.value)}/>
    <button type="button" className={styles.apply} disabled={busy || value === "" || !Number.isFinite(n)}
      onClick={() => onStep({kind: "cutoff", column: column.column, op, value: n})}>Apply</button>
    <span className={styles.hint}>{fmt(column.min)} – {fmt(column.max)}</span>
  </Row>;
}

function GroupControl({c, busy, onStep}: {c: Extract<Control, {kind: "group"}>; busy: boolean; onStep: (s: AdjustStep) => void}) {
  const [how, setHow] = useState<"sum" | "mean">("sum");
  return <Row title="Group rows" kind="group">
    <div className={styles.segment} role="group" aria-label="Totals or averages">
      {(["sum", "mean"] as const).map(h => <button key={h} type="button" data-on={how === h ? "yes" : "no"} disabled={busy}
        onClick={() => setHow(h)}>{h === "sum" ? "Totals" : "Averages"}</button>)}
    </div>
    {c.columns.map(g => <button key={g.column} type="button" className={styles.pill} disabled={busy}
      onClick={() => onStep({kind: "group", column: g.column, how})}>by {g.label}</button>)}
  </Row>;
}

function CompareControl({c, busy, onStep}: {c: Extract<Control, {kind: "compare"}>; busy: boolean; onStep: (s: AdjustStep) => void}) {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const listId = "compare-" + c.column.replace(/\W/g, "");
  const add = (v: string) => {
    const hit = c.values.find(x => x.toLowerCase() === v.trim().toLowerCase());
    if (hit && !picked.includes(hit) && picked.length < 6) setPicked(p => [...p, hit]);
    setText("");
  };
  return <Row title={`Compare ${c.label}`} kind="compare">
    {picked.map(p => <span key={p} className={styles.applied}>{p}
      <button type="button" aria-label={`Remove ${p}`} onClick={() => setPicked(x => x.filter(y => y !== p))}><X size={11}/></button></span>)}
    <input className={styles.search} list={listId} value={text} placeholder={`Add a ${c.label.toLowerCase()}…`} disabled={busy}
      aria-label={`Add a ${c.label} to compare`} onChange={e => setText(e.target.value)}
      onKeyDown={e => {if (e.key === "Enter") {e.preventDefault(); add(text);}}}
      onBlur={() => text && add(text)}/>
    <datalist id={listId}>{c.values.map(v => <option key={v} value={v}/>)}</datalist>
    <button type="button" className={styles.apply} disabled={busy || picked.length === 0}
      onClick={() => {onStep({kind: "compare", values: picked}); setPicked([]);}}>{picked.length > 1 ? "Compare" : "Show"}</button>
  </Row>;
}

function TypedTweak({busy, onSubmit}: {busy: boolean; onSubmit: (t: string) => void}) {
  const [text, setText] = useState("");
  return <form className={styles.typed} onSubmit={e => {e.preventDefault(); if (text.trim().length >= 2) {onSubmit(text.trim()); setText("");}}}>
    <input aria-label="Type a tweak" value={text} onChange={e => setText(e.target.value)} maxLength={200} disabled={busy}
      placeholder="Or type a tweak, e.g. only … · without … · by …"/>
    <button type="submit" disabled={busy || text.trim().length < 2}>Apply</button>
  </form>;
}

// ---------------------------------------------------------------------------
// Calculations: the person's own numbers
// ---------------------------------------------------------------------------

function CalcPanel({calc, onView}: {calc: CalcRef; onView: (v: AdjustedView | null) => void}) {
  const base = useMemo(() => Object.fromEntries(calc.inputs.map(i => [i.value, i.value])), [calc]);
  const [values, setValues] = useState<Record<string, string>>(base);
  const [history, setHistory] = useState<Record<string, string>[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(next: Record<string, string>, record = true) {
    setBusy(true); setError("");
    try {
      const r = await adjustApi.calc(calc.calc_id, next);
      if (r.status === "unusable") { setError(r.message); return; }
      if (record) setHistory(h => [...h, values]);
      setValues(next);
      const changed = calc.inputs.filter(i => next[i.value] !== i.value)
        .map(i => `${i.label}: ${i.value} → ${next[i.value]}`);
      onView(changed.length ? {line: r.line, table: r.table, labels: changed, chart:r.chart} : null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not recalculate.");
    } finally { setBusy(false); }
  }
  const [draft, setDraft] = useState<Record<string, string>>(base);
  const dirty = calc.inputs.some(i => draft[i.value] !== values[i.value]);
  return <div className={styles.body} data-testid="adjust-panel" aria-busy={busy}>
    <div className={styles.inputs}>
      {calc.inputs.map(i => <label key={i.value} className={styles.input}>
        <span>{i.label}</span>
        <input type="number" inputMode="decimal" value={draft[i.value]} disabled={busy} aria-label={i.label}
          onChange={e => setDraft(d => ({...d, [i.value]: e.target.value}))}/>
        {draft[i.value] !== i.value && <small>was {i.value}</small>}
      </label>)}
    </div>
    <div className={styles.trail}>
      <button type="button" className={styles.apply} disabled={busy || !dirty} onClick={() => run(draft)}>Recalculate</button>
      <button type="button" className={styles.soft} disabled={busy || !history.length} data-testid="adjust-undo"
        onClick={() => {const prev = history[history.length - 1]; setHistory(h => h.slice(0, -1)); setDraft(prev); run(prev, false);}}>
        <Undo2 size={13}/> Undo</button>
      <button type="button" className={styles.soft} disabled={busy}
        onClick={() => {setHistory([]); setDraft(base); setValues(base); onView(null);}}><RotateCcw size={13}/> Reset</button>
      {busy && <span className={styles.small}><LoaderCircle className={styles.spin} size={12}/> Recalculating in Python…</span>}
    </div>
    {error && <p className={styles.error} role="alert">{error}</p>}
  </div>;
}
