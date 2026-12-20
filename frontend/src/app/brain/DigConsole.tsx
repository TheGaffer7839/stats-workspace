"use client";
import {useEffect, useState} from "react";
import {Check, X} from "lucide-react";
import {STEP_LABELS, type StepName} from "@/lib/brain";
import type {AskState} from "./AskPanel";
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
  const startOf = (s: StepName) => state.steps[s]?.start ?? state.steps[s]?.at;
  const started = Math.min(...ORDER.map(s => startOf(s) ?? Infinity));
  if (!Number.isFinite(started)) return null;
  const finishOf = (s: StepName) => { const e = state.steps[s]; return e && e.state !== "active" ? e.at : undefined; };
  const need = state.need;
  const hosts = [...new Set([...(state.source?.web?.candidates ?? []).map(c => host(c.url)),
    ...((state.answer as {references?: {url?: string}[]} | null)?.references ?? []).map(r => host(r.url ?? ""))].filter(Boolean))].slice(0, 6);
  const end = state.busy ? now : Math.max(...ORDER.map(s => state.steps[s]?.at ?? 0));
  return <aside className={styles.console + (state.busy ? " bp-scan" : "")} aria-label="What the dig is doing">
    <div className={styles.head}>{state.busy ? <span className="bp-live-dot" aria-hidden/> : <Check size={12}/>}
      <b>{state.busy ? "Dig running" : "Dig finished"}</b><time>{((end - started) / 1000).toFixed(1)}s</time></div>
    <ol className={styles.steps}>{ORDER.map(name => {
      const e = state.steps[name];
      const st = e?.state ?? "waiting";
      const begin = startOf(name);
      const stop = st === "active" ? now : finishOf(name);
      return <li key={name} data-state={st}>
        <span className={styles.mark}>{st === "done" ? <Check size={11}/> : st === "error" || st === "stopped" ? <X size={11}/> : <i/>}</span>
        <span>{e?.label ?? STEP_LABELS[name]}</span>
        {begin !== undefined && stop !== undefined && end > started &&
          <span className={styles.elapsed} aria-hidden><i style={{
            left: (begin - started) / (end - started) * 100 + "%",
            width: Math.max(0, stop - begin) / (end - started) * 100 + "%",
          }}/></span>}
        <time>{begin !== undefined && stop ? (Math.max(0, stop - begin) / 1000).toFixed(1) + "s" : "--"}</time></li>;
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
