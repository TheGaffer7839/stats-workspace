"use client";
import {useEffect, useState} from "react";
import {Check, X} from "lucide-react";
import {STEP_LABELS, type StepName} from "@/lib/brain";
import type {AskState} from "./AskPanel";
import {digTimeline} from "@/lib/digTiming";
import styles from "./digConsole.module.css";

const ORDER: StepName[] = ["interpret", "source", "answer"];
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };

/** Left-column instrument for the ask page: real steps, real timings, what the dig is after and where it has looked. */
export default function DigConsole({state}: {state: AskState}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!state.busy) return;
    const t = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(t);
  }, [state.busy]);
  const timeline = digTimeline(state.steps, state.busy, now);
  if (!timeline) return null;
  const order = state.steps.open ? [...ORDER, "open" as const] : ORDER;
  const heading = state.busy ? "Dig running" : state.error ? (state.error.startsWith("Investigation stopped") ? "Dig stopped" : "Dig interrupted") : state.reading?.blocking && !state.answer ? "Awaiting clarification" : "Dig finished";
  const need = state.need;
  const hosts = [...new Set([...(state.source?.web?.candidates ?? []).map(c => host(c.url)),
    ...((state.answer as {references?: {url?: string}[]} | null)?.references ?? []).map(r => host(r.url ?? ""))].filter(Boolean))].slice(0, 6);
  return <aside className={styles.console + (state.busy ? " bp-scan" : "")} aria-label="What the dig is doing">
    <div className={styles.head}>{state.busy ? <span className="bp-live-dot" aria-hidden/> : state.error ? <X size={12}/> : state.reading?.blocking && !state.answer ? <span aria-hidden>·</span> : <Check size={12}/>}
      <b>{heading}</b><time>{(timeline.total / 1000).toFixed(1)}s</time></div>
    <ol className={styles.steps}>{order.map(name => {
      const e = state.steps[name];
      const st = e?.state ?? "waiting";
      const lane = timeline.lane(name);
      return <li key={name} data-state={st}>
        <span className={styles.mark}>{st === "done" ? <Check size={11}/> : st === "error" || st === "stopped" ? <X size={11}/> : <i/>}</span>
        <span>{e?.label ?? STEP_LABELS[name]}</span>
        <span className={styles.elapsed} aria-hidden>{lane && lane.duration > 0 && <i style={{
            left: lane.left + "%",
            width: lane.width + "%",
          }}/>}</span>
        <time>{lane ? (lane.duration / 1000).toFixed(1) + "s" : st === "done" ? "Included" : "--"}</time></li>;
    })}</ol>
    {need && <dl className={styles.need}>
      <dt>Looking for</dt><dd>{need.measure}{need.unit ? ` (${need.unit})` : ""}</dd>
      {need.entities.length > 0 && <><dt>About</dt><dd>{need.entities.slice(0, 4).join(", ")}</dd></>}
      {need.window && <><dt>Period</dt><dd>{need.window}</dd></>}
    </dl>}
    {(hosts.length > 0 || (state.source?.tried?.length ?? 0) > 0) && <div className={styles.sources}>
      <h4>Sources checked <b>{Math.max(hosts.length, state.source?.tried?.length ?? 0)}</b></h4>
      <ul>{hosts.map(h => <li key={h}>{h}</li>)}</ul></div>}
  </aside>;
}
