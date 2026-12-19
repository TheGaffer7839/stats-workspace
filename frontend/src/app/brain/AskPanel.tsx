"use client";
import {useCallback, useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowRight, ArrowUpRight, Check, CircleAlert, Info, LoaderCircle, Pencil, Radio, SearchX, Sparkles, Table2} from "lucide-react";
import {API_BASE_URL} from "@/lib/api";
import {catalogue, saveSourceSnapshot, type SourceSnapshot} from "@/lib/catalogue";
import {
  ask, depthLabel, emitStep,
  type BrainAnswer, type DataNeed, type Depth, type Issue, type Next, type Reading, type SourceResult,
  type StepEvent, type StepName,
} from "@/lib/brain";
import QuickChart from "./QuickChart";
import Explorer, {PartialCompareView, canExplore} from "./Explorer";
import {ASK_TIMEOUT_MESSAGE, createAskRun, isAskCurrent} from "@/lib/askRun";
import AnswerLayout from "./AnswerLayout";
import {ReceiptTrail} from "../EvidenceInstruments";
import AdjustAnswer, {hasAdjust, type AdjustedView} from "./AdjustAnswer";
import adjustStyles from "./adjust.module.css";
import {FactChips, Searched, Suggestion, layersOf} from "./Layered";
import styles from "./ask.module.css";

export interface AskRun {question: string; previous?: Pick<Reading,"question"> | null; correction?: string; depth?: Depth}

interface AskState {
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
      update(s => ({...s, steps: {...s.steps, [e.step]: e}}));
    };
    setState({...EMPTY, question: r.question, busy: true});
    const onAbort = () => {
      if (controller.current !== ctl) return;
      // Release the UI immediately, even if an analysis import cannot abort.
      if (ctl.signal.reason?.name === "TimeoutError") {
        setState(s => ({...s, busy: false, answer: null, error: ASK_TIMEOUT_MESSAGE}));
      }
    };
    ctl.signal.addEventListener("abort", onAbort, {once: true});
    try {
      const out = await ask(r.question, {
        previous: r.previous, correction: r.correction, depth: r.depth, signal: ctl.signal, onStep,
        onReading: (reading, need) => update(s => ({...s, reading, need})),
        onSource: source => update(s => ({...s, source})),
      });
      if (!current()) return;
      update(s => ({...s, answer: out.answer}));
      if (out.answer?.status === "analysis") await open(out.answer.next, r.question, onStep, ctl.signal);
    } catch (e) {
      update(s => ({...s, error: e instanceof Error ? e.message : "Something went wrong."}));
    } finally {
      lifetime.finish();
      ctl.signal.removeEventListener("abort", onAbort);
      if (current()) setState(s => ({...s, busy: false}));
    }
  }, [open]);

  const reset = useCallback(() => {controller.current?.abort(); setState(EMPTY);}, []);
  const stop = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    setState(s => ({...s, busy: false, answer: null, error: "Investigation stopped. You can edit your question or search the sources directly."}));
  }, []);
  return {state, run, reset, open, stop};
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
    {reading.issues.some(i => i.stop && (i.kind === "typo" || i.kind === "ambiguous" || i.kind === "premise")) ? <>
      <div className={styles.eyebrow}><Sparkles size={13} aria-hidden="true"/> Before I look anything up</div>
      <p className={styles.restatement}>“{reading.question}”: which did you mean?</p>
    </> : <>
      <div className={styles.eyebrow}><Sparkles size={13} aria-hidden="true"/> I read this as</div>
      <p className={styles.restatement}>{reading.restatement}</p>
    </>}
    <div className={styles.chips}>
      {need && <span className={styles.chip}>{need.label}</span>}
      <span className={styles.chip}>{reading.time.chosen}{reading.time.default_used ? " · my default" : ""}</span>
      {reading.entities.filter(e => e.named).map(e => <span key={e.name} className={styles.chip} data-status={e.status}
        title={e.note || undefined}>{e.name}{e.status === "nonexistent" ? " · not real" : e.status === "unknown" ? " · unsure" : ""}</span>)}
      <span className={styles.depth} role="group" aria-label="Depth">
        {(["quick fact", "analysis"] as Depth[]).map(d => <button key={d} type="button" disabled={busy}
          aria-pressed={reading.depth === d} onClick={() => reading.depth !== d && onDepth(d)}>{depthLabel(d)}</button>)}
      </span>
    </div>
    {reading.assumption && <p className={styles.assume}><Info size={14} aria-hidden="true"/><span><b>Assumed:</b> {reading.assumption.text}</span>
      {reading.assumption.alternative && <button type="button" disabled={busy} onClick={() => onPick(reading.assumption!.alternative!)}>
        Use “{reading.assumption.alternative}” instead</button>}</p>}
    {reading.issues.length > 0 && <ul className={styles.issues}>
      {reading.issues.map((i, n) => {
        const sev = severity(i);
        return <li key={n} className={TONE[sev]} data-severity={sev}>
          {sev === "info" ? <Info size={14} aria-hidden="true"/> : <CircleAlert size={14} aria-hidden="true"/>}<div><span>{i.message}</span>
            {sev === "block" && i.options.length > 0 && <div className={styles.options}>{i.options.slice(0, 3).map(o =>
              <button key={o} type="button" disabled={busy} onClick={() => onPick(o)}>{o} <ArrowRight size={12} aria-hidden="true"/></button>)}</div>}
          </div>
        </li>;
      })}
    </ul>}
    {need && !reading.blocking && <p className={styles.need}>Data needed: {need.summary}</p>}
    {editing ? <form className={styles.correct} onSubmit={e => {e.preventDefault(); if (text.trim().length >= 3) {onCorrect(text.trim()); setEditing(false); setText("");}}}>
      <label htmlFor="reading-fix" className="sr-only">What did you mean?</label>
      <input id="reading-fix" value={text} onChange={e => setText(e.target.value)} maxLength={300}
        placeholder="What did you mean? e.g. a different year, place or measure…"/>
      <button type="submit" disabled={text.trim().length < 3 || busy}>Re-read <ArrowRight size={13} aria-hidden="true"/></button>
      <button type="button" className={styles.ghost} onClick={() => setEditing(false)}>Cancel</button>
    </form> : <button type="button" className={styles.fix} disabled={busy} onClick={() => setEditing(true)}>
      <Pencil size={12} aria-hidden="true"/> Not quite? Correct it</button>}
  </section>;
}

export function AnswerCard({question, reading, answer, source, busy, alternatives, onOffer, onPick, onFollowUp, onOpen}: {
  question: string; reading: Reading | null;
  answer: BrainAnswer; source: SourceResult | null; busy: boolean; alternatives: string[];
  onPick: (option: string) => void;
  onOffer: (q: string) => void; onFollowUp: (q: string) => void; onOpen: (n: Next) => void;
}) {
  const [follow, setFollow] = useState("");
  const [view, setView] = useState<AdjustedView | null>(null);   // the answer after "Tweak it" changes
  if (answer.status === "analysis") {
    return <section className={styles.answer} aria-label="Answer"><p className={styles.line}>
      <LoaderCircle className={styles.spin} size={16} aria-hidden="true"/> Opening the data for the full analysis…</p></section>;
  }
  if (answer.status === "missing") {
    const layers = layersOf(answer);
    const hasMissingList = Boolean(layers.not_found?.length);
    const compactTitle = hasMissingList && layers.headline.length > 95 ? "Couldn’t verify these numbers yet." : layers.headline;
    return <section className={styles.missing} aria-label="What is missing" data-testid="missing">
      <div className={styles.eyebrow}><SearchX size={13} aria-hidden="true"/> Not found yet</div>
      <p className={styles.line}>{compactTitle}</p>
      {hasMissingList ? <div className={styles.missingTableWrap}>
        <table className={styles.missingTable}>
          <thead><tr><th scope="col">Requested data</th><th scope="col">Status</th></tr></thead>
          <tbody>
            {(layers.found ?? []).map(f => <tr key={"f-" + f}><td>{f}</td><td><span className={styles.statusFound}>Verified</span></td></tr>)}
            {(layers.not_found ?? []).map(f => <tr key={"m-" + f}><td>{f}</td><td><span className={styles.statusMissing}>Not found</span></td></tr>)}
          </tbody>
        </table>
      </div> : <FactChips found={layers.found} notFound={layers.not_found}/>}
      <Suggestion text={layers.suggestion} busy={busy} onAsk={onOffer}/>
      <Searched items={layers.searched}/>
      <div className={styles.links}>
        <Link href="/text"><Table2 size={14} aria-hidden="true"/> Paste your own table</Link>
        <Link href={"/discover?q=" + encodeURIComponent((reading?.restatement || question).slice(0,400))}>Find sources for this question <ArrowUpRight size={13} aria-hidden="true"/></Link>
      </div>
    </section>;
  }
  const layers = layersOf(answer);
  const chart = view ? view.chart : answer.chart;
  const table = view ? view.table : answer.table;
  const receipts = [...(answer.receipts ?? []), ...(source?.web?.receipts ?? [])]
    .filter((r, i, all) => !r.run_id || all.findIndex(k => k.run_id === r.run_id) === i);
  const evidence = Boolean(answer.source || answer.references?.length || answer.quotes?.length || receipts.length);
  const explore = !view && answer.data && canExplore(answer.data, answer.chart?.kind) ? answer.data : null;
  const partialCompare = !view && !explore && !chart && answer.data?.rows?.length ? answer.data : null;
  const hasVisualTable = Boolean(explore || partialCompare);
  const shape = {chart: Boolean(chart || explore || partialCompare), table: Boolean(table), evidence, caveats: answer.caveats.length > 0};
  const link = (url?: string | null) => {
    if (!url) return null;
    try {const u = new URL(url); return ["http:", "https:"].includes(u.protocol) && !u.username && !u.password ? u.href : null;}
    catch {return null;}
  };
  return <section className={styles.answer} aria-label="Answer" data-testid="answer">
    <AnswerLayout question={question} shape={shape} compose={!view && answer.kind !== "clarify"} slots={{
      Headline: <>
        <div className={styles.eyebrow}>{answer.kind === "clarify" ? <CircleAlert size={13} aria-hidden="true"/> : <Check size={13} aria-hidden="true"/>}
          {answer.kind === "clarify" ? "Clarification needed" : "Quick answer"}
          {view && <span className={adjustStyles.adjustedTag} data-testid="adjusted">Adjusted</span>}</div>
        <p className={`${styles.line} ${adjustStyles.fresh}`} key={view?.line ?? "base"}>{view ? view.line : layers.headline}</p>
        {!view && !hasVisualTable && <FactChips notFound={layers.not_found}/>}
        {view && view.labels.length > 0 && <div className={adjustStyles.changes}>{view.labels.map((l, i) =>
          <span key={i} className={styles.chip}>{l}</span>)}</div>}
        {view?.note && <p className={styles.small}>{view.note}</p>}
      </>,
      Visualization: explore
        ? <Explorer data={explore} chartKind={answer.chart?.kind} analysis={answer.analysis} missingFacts={layers.not_found} busy={busy} onAsk={onOffer}/>
        : partialCompare
          ? <PartialCompareView data={partialCompare} missingFacts={layers.not_found}/>
          : chart && <QuickChart chart={chart}/>,
      Observations: table && <details className={styles.obsDetails}>
        <summary>{answer.kind === "compute" ? "Show calculation steps" : hasVisualTable ? "Raw observation rows" : "Show the numbers"}</summary>
        <div className={styles.obsTableWrap}><table className={styles.obsTable}>
          <thead><tr>{table.columns.map((c,i)=><th key={i} scope="col">{c}</th>)}</tr></thead>
          <tbody>{table.rows.map((row,i)=><tr key={i}>{row.map((v,j)=><td key={j}>{String(v ?? "—")}</td>)}</tr>)}</tbody>
        </table></div>
      </details>,
      Evidence: <div className={styles.evidenceBox}>
        {answer.source && <p className={styles.small}>{view ? "Original source: " : "Source: "}{link(answer.source.url)
          ? <a href={link(answer.source.url)!} target="_blank" rel="noreferrer">{answer.source.name} <ArrowUpRight size={11} aria-hidden="true"/></a>
          : answer.source.name}{answer.evidence && !answer.quotes?.length ? <> · <q>{answer.evidence}</q></> : null}</p>}
        {answer.references?.map((r,i) => <p key={i} className={styles.small}>{link(r.url)
          ? <a href={link(r.url)!} target="_blank" rel="noreferrer">{r.name} <ArrowUpRight size={11} aria-hidden="true"/></a> : r.name}</p>)}
        <div className={styles.evidencePills}>
          {!!receipts.length && <details className={`${styles.pillDetails} ${styles.monidPill}`}><summary><Radio size={12} aria-hidden="true"/> Monid · {receipts.length} {receipts.length === 1 ? "receipt" : "receipts"}</summary><div className={styles.pillBody}><ReceiptTrail receipts={receipts}/></div></details>}
          {!!answer.quotes?.length && <details className={styles.pillDetails}><summary>Read source quotes ({answer.quotes.length})</summary>
            <div className={styles.pillBody}>{answer.quotes.map((r,i) => <p key={i}><q>{r.quote}</q> — {link(r.url) ? <a href={link(r.url)!} target="_blank" rel="noreferrer">{r.title} <ArrowUpRight size={11} aria-hidden="true"/></a> : r.title}</p>)}</div>
          </details>}
        </div>
        {!view && <Searched items={layers.searched}/>}
      </div>,
      Limitations: <ul className={styles.caveats}>{answer.caveats.map(c => <li key={c}>{c}</li>)}</ul>,
    }}/>
    {!view && (answer.offers.length > 0 || alternatives.length > 0) && <div className={styles.deeper}>
      <span>{answer.chart ? "Explore another question" : "Go deeper"}</span>
      <div>{answer.offers.map(o => <button key={o.question} type="button" disabled={busy} onClick={() => onOffer(o.question)}
        title={o.question}><b>{o.label}</b><small>{o.question}</small><ArrowRight size={14} aria-hidden="true"/></button>)}
        {alternatives.map(o => <button key={"alt-" + o} type="button" disabled={busy} onClick={() => onPick(o)}
          title={o}><b>Other reading</b><small>{o}</small><ArrowRight size={14} aria-hidden="true"/></button>)}</div>
    </div>}
    {hasAdjust(answer) && <AdjustAnswer question={question} reading={reading} answer={answer} onView={setView}/>}
    <div className={styles.links}>
      {answer.next && <button type="button" className={styles.ghost} disabled={busy} onClick={() => onOpen(answer.next as Next)}>
        <Table2 size={14} aria-hidden="true"/> Open the full table</button>}
    </div>
    {!view && <form className={styles.correct} onSubmit={e => {e.preventDefault(); if (follow.trim().length >= 3) {onFollowUp(follow.trim()); setFollow("");}}}>
      <label htmlFor="follow-up" className="sr-only">Ask a follow-up</label>
      <input id="follow-up" value={follow} onChange={e => setFollow(e.target.value)} maxLength={300}
        placeholder="Ask a follow-up, e.g. what about last year?…"/>
      <button type="submit" disabled={follow.trim().length < 3 || busy}>Ask <ArrowRight size={13} aria-hidden="true"/></button>
    </form>}
  </section>;
}

const PIPELINE_STAGES: {key: StepName; label: string}[] = [
  {key: "interpret", label: "Interpret"},
  {key: "source", label: "Monid & sources"},
  {key: "answer", label: "Verify & compute"},
];

/** Real progress only: do not imply an answer is complete before it arrives. */
export function Working({steps}:{steps:AskState["steps"]}){
  const [elapsed,setElapsed]=useState(0);
  useEffect(()=>{const start=Date.now();const timer=setInterval(()=>setElapsed(Math.floor((Date.now()-start)/1000)),1000);return ()=>clearInterval(timer);},[]);
  const step = Object.values(steps).reverse().find(s => s.state === "active");
  const completed = Object.values(steps).filter(s => s.state === "done");
  return <div className={styles.working} role="status">
    <div className={styles.workingTop}>
      <span className={styles.workingIcon}><LoaderCircle className={styles.spin} size={16} aria-hidden="true"/></span>
      <div className={styles.workingMeta}>
        <strong>{step?.label ?? "Starting investigation"}</strong>
        <small>{elapsed >= 15 ? "Fetching live sources and verifying exact numbers — you can stop at any time." : "Retrieving live evidence via Monid & public sources, then verifying in Python."}</small>
      </div>
      <time aria-hidden="true">{elapsed}s</time>
    </div>
    <ol className={styles.pipelineRail} aria-label="Investigation progress">
      {PIPELINE_STAGES.map((stage, i) => {
        const ev = steps[stage.key];
        const st = ev?.state ?? (i === 0 && !step ? "active" : "pending");
        return <li key={stage.key} className={styles.pipeStage} data-state={st}>
          <span className={styles.pipeDot}>{st === "done" ? <Check size={11} aria-hidden="true"/> : `0${i + 1}`}</span>
          <span>{stage.label}</span>
        </li>;
      })}
    </ol>
    <div className={styles.shimmerTrack}><div className={styles.shimmerBar}/></div>
    {completed.length > 0 && <div className={styles.workingDone}>Completed: {completed.map(s => s.label).join(" · ")}</div>}
  </div>;
}

/** Answer workspace: keep the actual answer ahead of diagnostics. */
export default function AskPanel({flow}: {flow: ReturnType<typeof useAsk>}) {
  const {state, run, open} = flow;
  const [openErr, setOpenErr] = useState("");
  if (!state.question) return null;
  const again = (r: Partial<AskRun>) => run({question: state.question, ...r});
  return <div className={styles.panel} aria-live="polite">
    <div className={styles.questionTitle}><span>Investigation</span><h2>{state.question}</h2></div>
    {state.busy&&<Working steps={state.steps}/>}
    {state.answer && <AnswerCard key={state.question + "|" + (state.answer.status === "answered" ? state.answer.line : state.answer.status)}
      question={state.question} reading={state.reading} answer={state.answer} source={state.source} busy={state.busy}
      alternatives={(state.reading?.issues ?? []).filter(i => !i.stop).flatMap(i => i.options).slice(0, 3)}
      onPick={option => again({correction: "I meant: " + option})}
      onOffer={q => run({question: q, previous:state.reading ?? {question:state.question}})}
      onFollowUp={q => run({question: q, previous: state.reading ?? {question:state.question}})}
      onOpen={n => {setOpenErr(""); open(n, state.question).catch(e => setOpenErr(e instanceof Error ? e.message : "Could not open."));}}/>}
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
      <Link href={"/discover?q=" + encodeURIComponent((state.reading?.restatement || state.question).slice(0,400))}>Find sources manually <ArrowUpRight size={12} aria-hidden="true"/></Link></p>}
  </div>;
}
