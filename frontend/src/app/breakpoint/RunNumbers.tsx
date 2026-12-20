"use client";

import {useEffect, useState} from "react";
import {ChartScatter, ChartLine, ChartColumn, Scale, ChevronDown, Sigma, Sparkles} from "lucide-react";
import RunChart, {type RunChartData} from "./RunChart";
import styles from "./runNumbers.module.css";

export interface DataTable {columns: string[]; rows: (string | number | null)[][]; records?: boolean}
type Trust = "solid" | "thin" | "too_few";
interface Offer {id: string; kind: string; label: string; why: string; n: number; data: Trust; data_note: string}
interface Result {ok?: boolean; steps?: string[]; sentence: string; data?: Trust; data_note?: string; thin?: boolean; retry?: boolean;
  chart?: RunChartData | null; rounded?: boolean}
interface Pick {key: string; label: string; source: string; run: () => Promise<Result>}

// Offer ids describe the operation and its real arguments in this table.
function invitation(o: Offer) {
  const [op, a, b] = o.id.split("|");
  const series = b ? a + " for " + b : a;
  const actions: Record<string, string> = {
    change: "measure the change in " + series,
    trend: "test the trend in " + series,
    breakpoint: "look for a turning point in " + series,
    two_groups: "compare " + a + " by " + b,
    many_groups: "compare " + a + " across " + b,
    shape: "see the spread of " + a,
    relationship: "check whether " + a + " and " + b + " move together",
    even_split: "test for an even split across " + a,
    split: "compare the " + b + " split by " + a,
    share_trend: "track the share by " + a + " over time",
    paired: "compare " + a + " and " + b + " across the measures",
  };
  return "Would you like to " + (actions[op] ?? "check “" + o.label + "”") + "?";
}

function ActionIcon({id}: {id: string}) {
  const Icon = /relationship/.test(id) ? ChartScatter : /trend|change|breakpoint/.test(id)
    ? ChartLine : /paired|groups/.test(id) ? Scale : ChartColumn;
  return <Icon size={17} aria-hidden/>;
}

const FIRST = 4;
const TRUST: Record<Trust, string> = {solid: "Enough data", thin: "Thin data", too_few: "Too few"};

async function call(body: unknown): Promise<unknown> {
  const response = await fetch("/api/breakpoint", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

/**
 * Breakpoint's own analysis on the data already in hand: it offers the tests that fit, and on a tap
 * shows the calculation step by step, then the result in one plain sentence. No preset answers.
 */
export default function RunNumbers({sources, share, title = "Run the numbers"}: {
  sources: {name: string; table: DataTable | null | undefined}[];
  share?: {agree: number; n: number; label: string};
  title?: string;
}) {
  const [picks, setPicks] = useState<(Pick & {trust: Trust; note: string; why: string})[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  const tables = JSON.stringify(sources.map(s => s.table ?? null));

  useEffect(() => {
    let stopped = false;
    (async () => {
      const found: (Pick & {trust: Trust; note: string; why: string})[] = [];
      if (share && share.n > 0) {
        const trust: Trust = share.n < 5 ? "too_few" : share.n < 30 ? "thin" : "solid";
        found.push({key: "share", label: share.label, source: "the count", trust, note: "", why: "Exact binomial test and a 95% range.",
          run: async () => await call({op: "share", agree: share.agree, n: share.n}) as Result});
      }
      for (const s of sources) {
        if (!s.table?.rows.length) continue;
        try {
          const o = await call({op: "offers", table: s.table}) as {offers?: Offer[]};
          for (const offer of o.offers ?? []) found.push({key: `${s.name}|${offer.id}`, label: invitation(offer), source: s.name,
            trust: offer.data, note: offer.data_note, why: offer.why,
            run: async () => await call({op: "run", table: s.table, id: offer.id}) as Result});
        } catch {/* no offers from this table */}
      }
      if (!stopped) setPicks(found.filter(p => p.trust !== "too_few"));
    })();
    return () => {stopped = true;};
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tables, share?.agree, share?.n]);

  if (!picks?.length) return null;
  const go = async (p: Pick) => {
    setActive(p.key); setResult(null); setBusy(true);
    try {setResult(await p.run());}
    catch (e) {
      // 503 = the analysis service did not answer in time; anything else = this test could not run on this data.
      const unreachable = e instanceof Error && (e.message === "503" || e.message === "Failed to fetch");
      setResult(unreachable
        ? {ok: false, retry: true, sentence: "Breakpoint's analysis is busy right now. Tap the test again in a moment."}
        : {ok: false, thin: true, sentence: "Not much data on this one yet, so this test can't run. Read the figures above with care."});
    }
    finally {setBusy(false);}
  };
  const done = result;
  return <section className={styles.run} data-testid="run-numbers">
    <header><Sigma size={15}/><h4>{title}</h4><span>Pick a question to see the result.</span></header>
    <div className={styles.chips}>
      {(all ? picks : picks.slice(0, FIRST)).map((p, i) => <button key={p.key} type="button" className={styles.chip} style={{"--i": i} as React.CSSProperties}
        data-active={active === p.key || undefined} data-trust={p.trust} onClick={() => go(p)} disabled={busy} title={`${p.why} ${p.note}`.trim()}>
        <span className={styles.action}><ActionIcon id={p.key}/>{p.label}</span><small>{TRUST[p.trust]} · from {p.source}</small>
      </button>)}
      {picks.length > FIRST && <button type="button" className={styles.more} onClick={() => setAll(a => !a)}>
        {all ? "Fewer tests" : `${picks.length - FIRST} more tests`}</button>}
    </div>
    {active && <div className={styles.work} aria-live="polite">
      {busy && <p className={styles.thinking}><span className={styles.beads} aria-hidden><i/><i/><i/></span>Calculating</p>}
      {done && result.chart && <div className={styles.picture}><RunChart chart={result.chart}/></div>}
      {done && <div className={styles.answer} data-trust={result.thin ? "thin" : result.data}>
        <p><Sparkles size={14}/> {result.sentence}</p>
        {result.rounded && <span className={styles.rounded} role="note">Rounded data</span>}
        {result.data && <small title={result.data_note}>{TRUST[result.data]}</small>}
      </div>}
      {done && !!result.steps?.length && <details className={styles.working}>
        <summary>Show the working <ChevronDown size={13}/></summary>
        <ol>{result.data_note && <li>{result.data_note}</li>}{result.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
      </details>}
    </div>}
  </section>;
}
