"use client";
import {STEP_LABELS, type StepName} from "@/lib/brain";
import type {AskState} from "./AskPanel";
import styles from "./assembly.module.css";

const ORDER: StepName[] = ["interpret", "source", "answer"];
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

/** While an answer is being built: the real steps lock into place, and each real piece the dig hands back pops in. Nothing invented. */
export default function Assembly({state}: {state: AskState}) {
  const need = state.need;
  const src = state.source;
  const pieces: {k: string; kind: string; text: string}[] = [];
  if (need) {
    pieces.push({k: "m", kind: "Measure", text: need.measure + (need.unit ? ` (${need.unit})` : "")});
    [...new Set(need.entities)].slice(0, 4).forEach(e => pieces.push({k: "e" + e, kind: "About", text: e}));
    if (need.window) pieces.push({k: "w", kind: "Period", text: need.window});
  }
  if (src?.catalogue) pieces.push({k: "c", kind: "Dataset", text: src.catalogue.name});
  const pages = new Set<string>();
  for (const c of src?.web?.candidates ?? []) {
    if (pages.has(c.url)) continue;
    pages.add(c.url);
    pieces.push({k: "u" + c.url, kind: "Source", text: c.title || host(c.url)});
    if (pages.size === 6) break;
  }
  return <div className={styles.assembly} aria-hidden>
    <div className={styles.blocks}>{ORDER.map((name, i) => {
      const st = state.steps[name]?.state ?? "waiting";
      return <div key={name} className={styles.block} data-state={st} style={{"--i": i} as React.CSSProperties}>
        <span className={styles.bar}><i/></span><small>{STEP_LABELS[name]}</small></div>;
    })}</div>
    {pieces.length > 0 && <div className={styles.pieces}>{pieces.map((p, i) =>
      <span key={p.k} className={styles.piece} data-kind={p.kind} style={{"--i": i} as React.CSSProperties}><b>{p.kind}</b>{p.text}</span>)}</div>}
  </div>;
}
