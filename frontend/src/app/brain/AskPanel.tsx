"use client";
import {useCallback, useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, CalendarDays, Check, ChevronDown, CircleAlert, Info, LoaderCircle, Pencil, Ruler, SearchX, ShieldCheck, Sparkles, Table2, Tag} from "lucide-react";
import {API_BASE_URL} from "@/lib/api";
import {catalogue, saveSourceSnapshot, type SourceSnapshot} from "@/lib/catalogue";
import {
  ask, brain, depthLabel, emitStep,
  type BrainAnswer, type DataNeed, type Depth, type Issue, type Next, type Reading, type SourceResult,
  type StepEvent, type StepName,
} from "@/lib/brain";
import QuickChart from "./QuickChart";
import Explorer from "./Explorer";
import {explorable} from "./explore";
import ChartAdjust from "./ChartAdjust";
import {analysisTable, observations, tableMeasures, plotMeasures} from "./observations";
import {ASK_TIMEOUT_MESSAGE, createAskRun, isAskCurrent} from "@/lib/askRun";
import {finishActiveSteps} from "@/lib/digTiming";
import AnswerLayout from "./AnswerLayout";
import {ReceiptTrail} from "../EvidenceInstruments";
import {receiptTotals} from "../receipt-math";
import AdjustAnswer, {hasAdjust, type AdjustedView} from "./AdjustAnswer";
import adjustStyles from "./adjust.module.css";
import {FactChips, Notes, Searched, Suggestion, Told, layersOf} from "./Layered";
import Choice, {TypeIt} from "./Choice";
import {canShowNearby} from "./nearby";
import Suggestions from "./Suggestions";
import Earlier from "./Earlier";
import Assembly from "./Assembly";
import SourceChips from "../SourceChips";
import FindingCards, {isFindingsTable} from "./FindingCards";
import styles from "./ask.module.css";
import RunNumbers, {type DataTable} from "@/app/breakpoint/RunNumbers";
import Butterfly from "@/app/compare/Butterfly";
import {matchedTable, pairedTable, thingsOf} from "@/lib/figureLabels";

export interface AskRun {question: string; previous?: Pick<Reading,"question"> | null; correction?: string; depth?: Depth}

export interface AskState {
  question: string;
  steps: Partial<Record<StepName, StepEvent>>;
  reading: Reading | null;
  need: DataNeed | null;
  source: SourceResult | null;
  answer: BrainAnswer | null;
  error: string;
  busy: boolean;
}

const EMPTY: AskState = {question: "", steps: {}, reading: null, need: null, source: null, answer: null, error: "", busy: false};

/** The whole Start flow: interpret -> source -> answer, then open the analysis when the depth asks for it. */
export function useAsk() {
  const [state, setState] = useState<AskState>(EMPTY);
  /** Every answer of this investigation, newest first. They stay until the investigation is closed. */
  const [past, setPast] = useState<AskState[]>([]);
  const latest = useRef<AskState>(EMPTY);
  useEffect(() => {latest.current = state;}, [state]);
  const router = useRouter();
  const controller = useRef<AbortController | null>(null);

  const open = useCallback(async (next: Next, question: string, onStep?: (e: StepEvent) => void, signal?: AbortSignal) => {
    emitStep("open", "active", next.kind === "catalogue" ? next.why : next.title, onStep);
    try {
      let snap: SourceSnapshot;
      if (next.kind === "catalogue") {
        const resp = await catalogue.fetch(next.entry_id, next.params, null, next.numeric ?? undefined);
        snap = {origin: "catalogue", entry: resp.entry, question, why: next.why || null,
          dataset_id: resp.dataset_id, session_id: resp.session_id, dataset_hash: resp.dataset_hash,
          source: resp.source, units: resp.units, profile: resp.profile, sufficiency: resp.sufficiency,
          analysis: resp.analysis, analysis_error: resp.analysis_error, meta: resp.meta};
      } else {
        const response = await fetch(`${API_BASE_URL}/evidence/import`, {method: "POST",
          headers: {"Content-Type": "application/json"}, body: JSON.stringify({preview_id: next.preview_id}), signal});
        const result = await response.json().catch(() => null);
        if (!response.ok || !result) throw new Error(typeof result?.detail === "string" ? result.detail : "Could not open that table.");
        snap = {...result, question, origin: "monid",
          why: `Table found for your question: ${next.title}. The answer is limited to the rows in this table.`};
      }
      signal?.throwIfAborted();
      saveSourceSnapshot(snap);
      emitStep("open", "done", snap.dataset_id, onStep);
      router.push("/source?ds=" + snap.dataset_id);
    } catch (e) {
      if (signal?.aborted) throw e;
      emitStep("open", "error", e instanceof Error ? e.message : undefined, onStep);
      throw e;
    }
  }, [router]);

  const run = useCallback(async (r: AskRun) => {
    controller.current?.abort();
    const lifetime = createAskRun();
    const ctl = lifetime.controller;
    controller.current = ctl;
    const current = () => isAskCurrent(controller.current, ctl);
    const update = (fn: (s: AskState) => AskState) => {if (current()) setState(fn);};
    const onStep = (e: StepEvent) => {
      if (e.state === "active") lifetime.startStage(e.step);
      update(s => ({...s, steps: {...s.steps, [e.step]: {...e, start: s.steps[e.step]?.start ?? (e.state === "active" ? e.at : undefined)}}}));
    };
    const before = latest.current;
    setPast(all => [...(before.answer && before.question !== r.question ? [before] : []),
      ...all.filter(p => p.question !== r.question && p.question !== before.question)]);
    setState({...EMPTY, question: r.question, busy: true});
    const onAbort = () => {
      if (controller.current !== ctl) return;
      // Release the UI immediately, even if an analysis import cannot abort.
      if (ctl.signal.reason?.name === "TimeoutError") {
        const at = Date.now();
        setState(s => ({...s, steps: finishActiveSteps(s.steps, at, "error"), busy: false, answer: null, error: ASK_TIMEOUT_MESSAGE}));
      }
    };
    ctl.signal.addEventListener("abort", onAbort, {once: true});
    try {
      let question = r.question;
      if (r.correction) {
        // What the person chose becomes the question itself, so the search, the title and any follow-up all use it.
        onStep({step: "interpret", state: "active", label: "Understanding your change", at: Date.now()});
        const fixed = await brain.interpret(r.question, {previous: r.previous, correction: r.correction, depth: r.depth}, ctl.signal);
        if (!current()) return;
        if ("reading" in fixed && fixed.reading.blocking) {
          update(s => ({...s, reading: fixed.reading, need: fixed.need}));
          return;
        }
        if ("reading" in fixed) question = fixed.reading.restatement;
        update(s => ({...s, question}));
      }
      const out = await ask(question, {
        previous: r.correction ? null : r.previous, depth: r.depth, signal: ctl.signal, onStep,
        onReading: (reading, need) => update(s => ({...s, reading, need})),
        onSource: source => update(s => ({...s, source})),
      });
      if (!current()) return;
      update(s => ({...s, answer: out.answer}));
      if (out.answer?.status === "analysis") await open(out.answer.next, question, onStep, ctl.signal);
    } catch (e) {
      update(s => ({...s, error: e instanceof Error ? e.message : "Something went wrong."}));
    } finally {
      lifetime.finish();
      ctl.signal.removeEventListener("abort", onAbort);
      if (current()) {
        const at = Date.now();
        setState(s => ({...s, steps: finishActiveSteps(s.steps, at, s.error ? "error" : "done"), busy: false}));
      }
    }
  }, [open]);

  const reset = useCallback(() => {controller.current?.abort(); setPast([]); setState(EMPTY);}, []);
  const stop = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    const at = Date.now();
    setState(s => ({...s, steps: finishActiveSteps(s.steps, at, "stopped"), busy: false, answer: null, error: "Investigation stopped. You can edit your question or search the sources directly."}));
  }, []);
  return {state, past, run, reset, open, stop};
}

/** Only real problems look like problems. Older answers carry no severity: a stop blocks, a broken premise warns, the rest is info. */
function severity(issue: Issue): "block" | "warning" | "info" {
  if (issue.severity) return issue.severity;
  if (issue.stop) return "block";
  return ["nonexistent", "impossible", "forecast"].includes(issue.kind) ? "warning" : "info";
}
const TONE = {block: styles.issueHard, warning: styles.issueSoft, info: styles.issueInfo};

export function ReadingCard({reading, need, busy, onCorrect, onPick, onDepth}: {
  reading: Reading; need: DataNeed | null; busy: boolean;
  onCorrect: (text: string) => void; onPick: (option: string) => void; onDepth: (d: Depth) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  return <section className={styles.reading} aria-label="How the question was read" data-testid="reading"
    data-blocking={reading.blocking ? "yes" : "no"}>
    {reading.blocking ? <div className={styles.eyebrow}><Sparkles size={13}/> Before I look anything up</div> : <>
      <div className={styles.eyebrow}><Sparkles size={13}/> I read this as</div>
      <p className={styles.restatement}>{reading.restatement}</p>
    <div className={styles.chips}>
      {need && <span className={styles.chip}><Ruler size={12}/> {need.label}</span>}
      <span className={styles.chip}><CalendarDays size={12}/> {reading.time.start && reading.time.end && reading.time.start !== reading.time.end
        ? <span className={styles.period} title={reading.time.chosen}>{reading.time.start}<i aria-hidden/><span className="sr-only"> to </span>{reading.time.end}</span>
        : reading.time.chosen}{reading.time.default_used ? " · my default" : ""}</span>
      {reading.entities.filter(e => e.named).map(e => <span key={e.name} className={styles.chip} data-status={e.status}
        title={e.note || undefined}>{e.status === "nonexistent" ? <CircleAlert size={12}/> : <Tag size={12}/>} {e.name}{e.status === "nonexistent" ? " · not real" : e.status === "unknown" ? " · unsure" : ""}</span>)}
      <span className={styles.depth} role="group" aria-label="Depth">
        {(["quick fact", "analysis"] as Depth[]).map(d => <button key={d} type="button" disabled={busy}
          aria-pressed={reading.depth === d} onClick={() => reading.depth !== d && onDepth(d)}>{depthLabel(d)}</button>)}
      </span>
    </div>
    </>}
    {reading.assumption && <p className={styles.assume}><Info size={14}/><span><b>Assumed:</b> {reading.assumption.text}</span>
      {reading.assumption.alternative && <button type="button" disabled={busy} onClick={() => onPick(reading.assumption!.alternative!)}>
        Use “{reading.assumption.alternative}” instead</button>}</p>}
    {reading.issues.length > 0 && <ul className={styles.issues}>
      {reading.issues.map((i, n) => {
        const sev = severity(i);
        return <li key={n} className={TONE[sev]} data-severity={sev}>
          {sev === "info" ? <Info size={14}/> : <CircleAlert size={14}/>}<div><span>{i.message}</span>
            {sev === "block" && i.options.length > 0 && <div className={styles.options}>{i.options.slice(0, 3).map(o =>
              <Choice key={o} option={o} busy={busy} onPick={onPick}/>)}</div>}
          </div>
        </li>;
      })}
    </ul>}
    {reading.blocking && <TypeIt busy={busy} onPick={onPick}/>}
    {need && !reading.blocking && <details className={styles.need}><summary>What data this needs</summary><p>{need.summary}</p></details>}
    {editing ? <form className={styles.correct} onSubmit={e => {e.preventDefault(); if (text.trim().length >= 3) {onCorrect(text.trim()); setEditing(false); setText("");}}}>
      <label htmlFor="reading-fix" className="sr-only">What did you mean?</label>
      <input id="reading-fix" autoFocus value={text} onChange={e => setText(e.target.value)} maxLength={300}
        placeholder="What did you mean? e.g. a different year, place or measure"/>
      <button type="submit" disabled={text.trim().length < 3 || busy}>Re-read <ArrowRight size={13}/></button>
      <button type="button" className={styles.ghost} onClick={() => setEditing(false)}>Cancel</button>
    </form> : !reading.blocking && <button type="button" className={styles.fix} disabled={busy} onClick={() => setEditing(true)}>
      <Pencil size={12}/> Not quite? Correct it</button>}
  </section>;
}

export function AnswerCard({question, reading, answer, source, busy, onOffer, onFollowUp, onOpen}: {
  question: string; reading: Reading | null;
  answer: BrainAnswer; source: SourceResult | null; busy: boolean;
  onOffer: (q: string) => void; onFollowUp: (q: string) => void; onOpen: (n: Next) => void;
}) {
  const [follow, setFollow] = useState("");
  const [view, setView] = useState<AdjustedView | null>(null);   // the answer after "Tweak it" changes
  const [showReceipts, setShowReceipts] = useState(false);
  if (answer.status === "analysis") {
    return <section className={styles.answer} aria-label="Answer"><p className={styles.line}>
      <LoaderCircle className={styles.spin} size={16}/> Opening the data for the full analysis…</p></section>;
  }
  if (answer.status === "missing") {
    const layers = layersOf(answer);
    return <section className={styles.missing} aria-label="What is missing" data-testid="missing">
      <div className={styles.eyebrow}><SearchX size={13}/> Not found yet</div>
      <p className={styles.line}>{layers.headline}</p>
      <FactChips found={layers.found} notFound={layers.not_found}/>
      <Suggestion text={layers.suggestion} busy={busy} onAsk={onOffer}/>
      <Searched items={layers.searched}/>
      <div className={styles.links}>
        <Link href="/text"><Table2 size={14}/> Paste your own table</Link>
        <Link href={"/discover?q=" + encodeURIComponent((reading?.restatement || question).slice(0,400))}>Find sources for this question <ArrowUpRight size={13}/></Link>
      </div>
    </section>;
  }
  const layers = layersOf(answer);
  const chart = view ? view.chart : answer.chart;
  const table = view ? view.table : answer.table;
  const receipts = [...(answer.receipts ?? []), ...(source?.web?.receipts ?? [])]
    .filter((r, i, all) => !r.run_id || all.findIndex(k => k.run_id === r.run_id) === i);
  const monidTotals = receipts.length ? receiptTotals(receipts) : null;
  const evidence = Boolean(answer.source || answer.references?.length || answer.quotes?.length || receipts.length);
  const ex = !view && explorable(answer.data, chart?.kind);
  const explore = ex ? answer.data : null;
  const data = view ? table : answer.data ?? table;
  const chartRows = tableMeasures(chart?.table);
  const answerRows = tableMeasures(data);
  const rows = (chartRows[0]?.marks.length ?? 0) > (answerRows[0]?.marks.length ?? 0) ? chartRows : answerRows;
  // A list of research notes is evidence, never a sample of observations.
  const sample = !view && chart?.table && chartRows.length && rows === chartRows
    ? chart.table : answer.data ?? (answerRows.length && answer.kind !== "findings" ? table : null);
  // "A vs B" across several measures: a matched table read from this answer's own sentences and data rows.
  const named = (reading?.entities ?? []).filter(e => e.named).map(e => e.name);
  const col = (t: {columns: string[]; rows: unknown[][]} | null | undefined, name: string) =>
    t ? t.rows.map(r => String(r[t.columns.indexOf(name)] ?? "")) : [];
  const found = view || ex ? null : matchedTable(thingsOf(question, named),
    [answer.line, layers.headline, ...col(table, "finding"), ...col(answer.data, "quote")].filter(Boolean));
  const pairRows = found ? found.rows.filter(r => found.things[0] in r.values && found.things[1] in r.values)
    .map(r => ({measure: r.measure, unit: r.unit, a: r.values[found.things[0]], b: r.values[found.things[1]]})) : [];
  const matched = pairRows.length >= 2 ? found : null;
  const pairSource = matched ? {name: "the side-by-side table", table: pairedTable(matched) as DataTable} : null;
  const measures = ex ? observations(ex) : answer.kind === "compute" ? [] : rows;
  const labeled = chart?.title && measures[0]?.name === "value"
    ? [{...measures[0], name: chart.title}, ...measures.slice(1)] : measures;
  const figureWithSeries = chart?.kind === "figure" && (measures[0]?.marks.length ?? 0) > 1;
  const visual = explore
    ? <Explorer data={explore} chartKind={chart?.kind} analysis={answer.analysis}/>
    : chart && <QuickChart chart={chart}/>;
  const shape = {chart: Boolean(chart || explore || measures.length || sample?.rows.length || matched), table: Boolean(table), evidence, caveats: answer.caveats.length > 0};
  const link = (url?: string | null) => {
    if (!url) return null;
    try {const u = new URL(url); return ["http:", "https:"].includes(u.protocol) && !u.username && !u.password ? u.href : null;}
    catch {return null;}
  };
  return <section className={styles.answer} aria-label="Answer" data-testid="answer">
    <AnswerLayout question={question} shape={shape} compose={!view && answer.kind !== "clarify"} slots={{
      Headline: <>
        {(view || !answer.verdict) && <div className={styles.eyebrow}>{answer.kind === "clarify" ? <CircleAlert size={13}/> : <Check size={13}/>}
          {answer.kind === "clarify" ? "Clarification needed" : "Quick answer"}
          {view && <span className={adjustStyles.adjustedTag} data-testid="adjusted">Adjusted</span>}</div>}
        {view ? <p className={`${styles.line} ${adjustStyles.fresh}`} key={view.line}>{view.line}</p>
          : <Told text={layers.headline} verdict={answer.verdict}/>}
        {monidTotals && <div className={styles.monidBar}>
          <button type="button" className={styles.monidStrip} aria-expanded={showReceipts} onClick={() => setShowReceipts(s => !s)}>
            <span className={styles.monidLeft}><ShieldCheck size={14}/><b>Monid verified</b>
              <span className={styles.monidMeta}>{monidTotals.unique} run{monidTotals.unique === 1 ? "" : "s"} · USD {monidTotals.recorded.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 4})}</span>
            </span>
            <span className={styles.monidAction}>{showReceipts ? "Hide receipts" : "View receipts"} <ChevronDown size={13}/></span>
          </button>
          {showReceipts && <div className={styles.monidBody}><ReceiptTrail receipts={receipts}/></div>}
        </div>}
        {!view && <FactChips notFound={layers.not_found}/>}
        {view && view.labels.length > 0 && <div className={adjustStyles.changes}>{view.labels.map((l, i) =>
          <span key={i} className={styles.chip}>{l}</span>)}</div>}
        {view?.note && <p className={styles.small}>{view.note}</p>}
      </>,
      Visualization: <>
        {matched ? <Butterfly things={[matched.things[0], matched.things[1]]} rows={pairRows}/> : <>
        {figureWithSeries && visual}
        <ChartAdjust key={view?.line ?? "original"} measures={plotMeasures(chart, labeled)}>{figureWithSeries ? null : visual}</ChartAdjust></>}
        {!view && (sample || pairSource) && <RunNumbers sources={[...(pairSource ? [pairSource] : []),
          ...(sample && !pairSource ? [{name: "this answer's data", table: analysisTable(sample, answer.data, reading?.unit, col(table, "finding")) as DataTable}] : [])]}/>}
      </>,
      Observations: table && (isFindingsTable(table) ? <FindingCards table={table} quotes={answer.quotes}/> : <details className={styles.small}>
        <summary>{answer.kind === "compute" ? "Show calculation steps" : "Show the numbers"}</summary>
        <div className={styles.dataTableWrap}><table className={styles.dataTable}>
          <thead><tr>{table.columns.map((c,i)=><th key={i} scope="col">{c}</th>)}</tr></thead>
          <tbody>{table.rows.map((row,i)=><tr key={i}>{row.map((v,j)=><td key={j}>{String(v ?? "—")}</td>)}</tr>)}</tbody>
        </table></div>
      </details>),
      Evidence: <>
        <SourceChips label={view ? "Original sources" : "Sources"} sources={[...(answer.source ? [answer.source] : []),
          ...(answer.references ?? []), ...(answer.quotes ?? []).map(q => ({name: q.title, url: q.url}))]
          .map(r => ({name: r.name, url: link(r.url)}))}/>
        {!!answer.quotes?.length && <details className={styles.small}><summary>Read source quotes ({answer.quotes.length})</summary>
          {answer.quotes.map((r,i) => <p key={i}><q>{r.quote}</q> — {link(r.url) ? <a href={link(r.url)!} target="_blank" rel="noreferrer">{r.title} <ArrowUpRight size={11}/></a> : r.title}</p>)}
        </details>}
        {!view && <Searched items={layers.searched}/>}
      </>,
      Limitations: <Notes items={answer.caveats}/>,
    }}/>
    {hasAdjust(answer) && <AdjustAnswer question={question} reading={reading} answer={answer} onView={setView}/>}
    <div className={styles.links}>
      {answer.next && <button type="button" className={styles.ghost} disabled={busy} onClick={() => onOpen(answer.next as Next)}>
        <Table2 size={14}/> Would you like to open the full table?</button>}
    </div>
    {!view && <form className={styles.correct} onSubmit={e => {e.preventDefault(); if (follow.trim().length >= 3) {onFollowUp(follow.trim()); setFollow("");}}}>
      <label htmlFor="follow-up" className="sr-only">Ask a follow-up</label>
      <input id="follow-up" value={follow} onChange={e => setFollow(e.target.value)} maxLength={300}
        placeholder="Ask a follow-up"/>
      <button type="submit" disabled={follow.trim().length < 3 || busy}>Ask <ArrowRight size={13}/></button>
    </form>}
  </section>;
}

/** Real progress only: do not imply an answer is complete before it arrives. */
export function Working({steps}:{steps:AskState["steps"]}){
  const [elapsed,setElapsed]=useState(0);
  useEffect(()=>{const start=Date.now();const timer=setInterval(()=>setElapsed(Math.floor((Date.now()-start)/1000)),1000);return ()=>clearInterval(timer);},[]);
  const step = Object.values(steps).reverse().find(s => s.state === "active");
  const completed = Object.values(steps).filter(s => s.state === "done");
  return <div className={styles.working+" bp-scan"} role="status">
    <span className={styles.workingIcon}><LoaderCircle className={styles.spin} size={18}/></span>
    <div><strong>{step?.label ?? "Starting investigation"}</strong><small>{elapsed >= 15 ? "This step can take a little longer. You can stop at any time." : "The answer will appear here as soon as it is ready."}</small>{completed.length > 0 && <small>Completed: {completed.map(s => s.label).join(" · ")}</small>}</div>
    <time aria-hidden="true">{elapsed}s</time>
  </div>;
}

/** Answer workspace: keep the actual answer ahead of diagnostics. */
export default function AskPanel({flow}: {flow: ReturnType<typeof useAsk>}) {
  const {state, past, run, open} = flow;
  const [openErr, setOpenErr] = useState("");
  if (!state.question) return null;
  const again = (r: Partial<AskRun>) => run({question: state.question, ...r});
  return <div className={styles.panel} aria-live="polite">
    <div className={styles.questionTitle}><span>Investigation</span><h2>{state.question}</h2></div>
    {state.busy&&<><Working steps={state.steps}/><Assembly state={state}/></>}
    {state.answer && <AnswerCard key={state.question + "|" + (state.answer.status === "answered" ? state.answer.line : state.answer.status)}
      question={state.question} reading={state.reading} answer={state.answer} source={state.source} busy={state.busy}
      onOffer={q => run({question: q, previous:state.reading ?? {question:state.question}})}
      onFollowUp={q => run({question: q, previous: state.reading ?? {question:state.question}})}
      onOpen={n => {setOpenErr(""); open(n, state.question).catch(e => setOpenErr(e instanceof Error ? e.message : "Could not open."));}}/>}
    <Suggestions key={"near|" + state.question} claim={state.question} digging={!canShowNearby(state.busy, state.answer, state.reading?.blocking)} onDig={q => run({question: q})}/>
    {state.reading && (state.reading.blocking ? <ReadingCard reading={state.reading} need={state.need} busy={state.busy}
      onCorrect={text => again({correction: text})}
      onPick={option => again({correction: "I meant: " + option})}
      onDepth={depth => again({depth})}/> : <details className={styles.readingDetails}>
        <summary>Question interpretation & assumptions</summary>
        <ReadingCard reading={state.reading} need={state.need} busy={state.busy}
          onCorrect={text => again({correction:text})}
          onPick={option=>again({correction:"I meant: "+option})}
          onDepth={depth=>again({depth})}/>
      </details>)}
    {(state.error || openErr) && <p className={styles.error} role="alert">{state.error || openErr}{" "}
      <Link href={"/discover?q=" + encodeURIComponent((state.reading?.restatement || state.question).slice(0,400))}>Find sources manually <ArrowUpRight size={12}/></Link></p>}
    <Earlier past={past} busy={state.busy} onAsk={(question, previous) => run({question, previous})} onOpen={open}/>
  </div>;
}
