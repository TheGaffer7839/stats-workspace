"use client";
import {ArrowRight, Check, CircleDashed, Search} from "lucide-react";
import type {BrainAnswer, Layers} from "@/lib/brain";
import styles from "./ask.module.css";

/** The answer in layers. Uses the brain's `layers` when present, otherwise derives them from the older fields. */
export function layersOf(answer: BrainAnswer): Layers {
  if (answer.status === "analysis") return {headline: ""};
  const given = answer.layers;
  if (answer.status === "missing") {
    const parsedMissing = parseMissingFacts(answer.line);
    const notFound = given?.not_found?.length ? given.not_found : parsedMissing;
    return {
      headline: given?.headline || shortHeadline(answer.line),
      found: given?.found ?? [],
      not_found: notFound,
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

function parseMissingFacts(line: string): string[] {
  const m = line.match(/^I couldn[’']t find\s+(.+?)(?:\s+in the pages I read:|\s+A reliable answer needs|\.|$)/i);
  if (!m) return [];
  const parts = m[1].split(/\s*;\s*/).map(s => s.replace(/\.$/, "").trim()).filter(Boolean);
  return parts.length >= 2 || (parts.length === 1 && parts[0].length > 35) ? parts : [];
}

/** "I couldn't find X in the pages I read: A, B" -> "I couldn't find X." (the pages go in the fold). */
function shortHeadline(line: string): string {
  const cut = line.split(/ in the pages I read:| A reliable answer needs /)[0].trim();
  return /[.!?]$/.test(cut) ? cut : cut + ".";
}

export function FactChips({found = [], notFound = []}: {found?: string[]; notFound?: string[]}) {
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
