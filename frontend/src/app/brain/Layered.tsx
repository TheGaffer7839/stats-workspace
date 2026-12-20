"use client";
import {Hash, Info, BookOpen, ArrowRight, Check, CircleDashed, CircleHelp, Scale, Search, StickyNote, X, type LucideIcon} from "lucide-react";
import type {BrainAnswer, Layers} from "@/lib/brain";
import styles from "./ask.module.css";

/** The answer in layers. Uses the brain's `layers` when present, otherwise derives them from the older fields. */
export function layersOf(answer: BrainAnswer): Layers {
  if (answer.status === "analysis") return {headline: ""};
  const given = answer.layers;
  if (answer.status === "missing") {
    return {
      headline: given?.headline || shortHeadline(answer.line),
      found: given?.found ?? [],
      not_found: given?.not_found ?? [],
      searched: given?.searched?.length ? given.searched : answer.tried,
      suggestion: given ? given.suggestion ?? null : answer.options[0] ?? null,
    };
  }
  return {
    headline: given?.headline || answer.line,
    found: given?.found ?? [],
    not_found: given?.not_found ?? [],
    searched: given?.searched ?? [],
    suggestion: given?.suggestion ?? null,
  };
}

/** "I couldn't find X in the pages I read: A, B" -> "I couldn't find X." (the pages go in the fold). */
function shortHeadline(line: string): string {
  const cut = line.split(/ in the pages I read:| A reliable answer needs /)[0].trim();
  return /[.!?]$/.test(cut) ? cut : cut + ".";
}

export function FactChips({found = [], notFound = []}: {found?: string[]; notFound?: string[]}) {
  // A chip names one fact. Longer research notes belong in "Notes and limits", not in a row of chips.
  const brief = (f: string) => f.length <= 60;
  found = found.filter(brief); notFound = notFound.filter(brief);
  if (!found.length && !notFound.length) return null;
  return <ul className={styles.facts} aria-label="Facts">
    {found.map(f => <li key={"f" + f} className={styles.factFound}><Check size={12}/> {f}</li>)}
    {notFound.map(f => <li key={"n" + f} className={styles.factMissing}><CircleDashed size={12}/> {f} <span>not found</span></li>)}
  </ul>;
}

export function Suggestion({text, busy, onAsk}: {text?: string | null; busy: boolean; onAsk: (q: string) => void}) {
  if (!text) return null;
  return <button type="button" className={styles.suggest} disabled={busy} onClick={() => onAsk(text)}>
    <span>Try instead</span>{text}<ArrowRight size={13}/>
  </button>;
}

/** Everything that was searched, folded away until someone wants it. URLs become short links. */
export function Searched({items = []}: {items?: string[]}) {
  const rows = items.filter(i => i && !/^catalogue$|^Wikipedia$/i.test(i.trim()));
  if (!rows.length) return null;
  return <details className={styles.searched}>
    <summary><Search size={12}/> What I searched ({rows.length})</summary>
    <ul>{rows.map((r, i) => <li key={i}>{linkify(r)}</li>)}</ul>
  </details>;
}

function linkify(text: string) {
  const parts = text.split(/(https?:\/\/[^\s,]+)/g);
  return parts.map((p, i) => {
    if (!/^https?:\/\//.test(p)) return <span key={i}>{p}</span>;
    let label = p;
    try {const u = new URL(p); label = u.hostname.replace(/^www\./, "") + (u.pathname.length > 1 ? u.pathname.slice(0, 28) + (u.pathname.length > 28 ? "…" : "") : "");} catch {}
    return <a key={i} href={p} target="_blank" rel="noreferrer">{label}</a>;
  });
}

const VERDICT: Record<string, {label: string; icon: LucideIcon}> = {
  supported: {label: "The evidence backs it", icon: Check},
  contradicted: {label: "The evidence goes against it", icon: X},
  mixed: {label: "The evidence is mixed", icon: Scale},
  inconclusive: {label: "Not settled yet", icon: CircleHelp},
};

/** Splits on sentence ends only: not on "U.S. adults", "vs. 3" or a decimal point. */
export function sentences(text: string): string[] {
  const out: string[] = [];
  let start = 0;
  for (const m of text.matchAll(/[.!?]["”’)]?\s+(?=["“(]?[A-Z0-9])/g)) {
    const end = m.index + m[0].length;
    if (/(?:\b[A-Z]|\b(?:vs|approx|no|mt|st|dr|mr|mrs|ms|prof|inc|ltd|e\.g|i\.e))\.\s+$/i.test(text.slice(start, end))) continue;
    // Parenthesized references and source titles belong to the preceding claim.
    const fragment = text.slice(start, end).trim();
    if (fragment.lastIndexOf("(") > fragment.lastIndexOf(")") ||
        fragment.lastIndexOf("[") > fragment.lastIndexOf("]")) continue;
    if (out.length && /^\([^()]+\)[.!?]?$/.test(fragment)) out[out.length - 1] += " " + fragment;
    else out.push(fragment);
    start = end;
  }
  const rest = text.slice(start).trim();
  if (out.length && /^\([^()]+\)[.!?]?$/.test(rest)) {
    out[out.length - 1] += " " + rest;
    return out;
  }
  return rest ? [...out, rest] : out;
}

/** The answer told in steps: the verdict, the one main point in large type, then each further point on its own line. */
export function Told({text, verdict}: {text: string; verdict?: string | null}) {
  const v = verdict ? VERDICT[verdict] : undefined;
  const Icon = v?.icon;
  // The pill already says it, so a bare opening "Supported." is not repeated.
  const body = v ? text.replace(/^\s*(supported|contradicted|mixed|inconclusive)\s*[.:]\s+/i, "") : text;
  const [first, ...rest] = sentences(body);
  return <div className={styles.told}>
    {v && Icon && <span className={styles.verdict} data-verdict={verdict}><Icon size={14}/> {v.label}</span>}
    <p className={styles.line}><span>{withSources(first ?? body)}</span></p>
    <EvidenceSteps items={rest}/>
  </div>;
}

/** Give each supporting point a marker without inferring a trend or a score. */
export function EvidenceSteps({items, notes = false}: {items: string[]; notes?: boolean}) {
  if (!items.length) return null;
  return <ul className={styles.trail}>{items.map((text, i) => {
    const Icon = notes ? (text.startsWith("Still open") ? CircleHelp : Info)
      : /\d/.test(text) ? Hash : /\[.+\]/.test(text) ? BookOpen : ArrowRight;
    return <li key={i}><span aria-hidden><Icon size={14}/></span><div>{withSources(text)}</div></li>;
  })}</ul>;
}

/** "[World Bank]" reads as a small tag instead of interrupting the sentence. */
function withSources(text: string) {
  return text.split(/(\[[^\]]{2,160}\])/g).map((part, i) => {
    if (!/^\[.*\]$/.test(part)) return <Figures key={i} text={part}/>;
    const name = part.slice(1, -1);
    return <span key={i} className={styles.cite} title={name}>{name.length > 34 ? name.slice(0, 32).trimEnd() + "…" : name}</span>;
  });
}

/** Limits of the answer, folded: short ones first, long lists broken into lines. */
export function Notes({items}: {items: string[]}) {
  const lines = items.flatMap(item => {
    const open = item.match(/^Not settled by the evidence found:\s*([\s\S]*)$/);
    return open ? open[1].split(/\s*;\s+(?=[A-Z])/).map(t => "Still open: " + t.replace(/[.;\s]+$/, "") + ".") : [item];
  });
  if (!lines.length) return null;
  return <details className={styles.notes}>
    <summary><StickyNote size={13}/> Notes and limits ({lines.length})</summary>
    <EvidenceSteps items={lines} notes/>
  </details>;
}

/** Figures inside a sentence ("r = -0.73", "45%", "136 places") set in the number font so they read at a glance. */
export function Figures({text}: {text: string}) {
  const parts = text.split(/((?:\b[rp]\s*[=<>]\s*)?(?<![\p{L}\d.,])[-−+]?\$?\d+(?:,\d{3})*(?:\.\d+)?(?![\p{L}\d])(?:\s?(?:%|percent|pp))?)/gu);
  return <>{parts.map((p, i) => i % 2 ? <span key={i} className={styles.fig}>{p}</span> : p)}</>;
}
