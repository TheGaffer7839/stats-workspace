"use client";
import {useId, useState} from "react";
import {ArrowRight, Pencil} from "lucide-react";
import styles from "./ask.module.css";

const THING = "country|countries|place|region|city|year|years|period|date|measure|metric|group|team|league|person|product|thing|one";

/** "Use a different country" or "ask about a real African country" names no country: it asks for input, it is not an answer. */
export function needsInput(option: string) {
  return new RegExp(`\\b(an?|some|any|another|other|different|specific)\\s+(?:[\\w-]+\\s+){0,2}(${THING})\\b`, "i").test(option)
    || /\b(specify|type|enter|tell me|something else|somewhere else|someone else)\b/i.test(option);
}

/** "Use a different country" -> "country", so the box can ask for exactly that. */
function wanted(option: string) {
  const w = option.toLowerCase().match(new RegExp(`\\b(${THING})\\b`))?.[1] ?? "";
  return w === "one" || w === "thing" ? "" : w === "countries" ? "country" : w === "years" ? "year" : w;
}

/** Always there under the options, so nobody is limited to what was guessed. */
export function TypeIt({busy, onPick}: {busy: boolean; onPick: (text: string) => void}) {
  const [text, setText] = useState("");
  const id = useId(), value = text.trim();
  return <form className={styles.choice} onSubmit={e => {e.preventDefault(); if (value && !busy) onPick(value);}}>
    <label htmlFor={id}>Or say it your way</label>
    <div><input id={id} value={text} maxLength={200} disabled={busy} onChange={e => setText(e.target.value)} placeholder="Type what you meant"/>
      <button type="submit" disabled={!value || busy}>Use this <ArrowRight size={13}/></button></div>
  </form>;
}

export default function Choice({option, label, busy, onPick}: {
  option: string; label?: string; busy: boolean; onPick: (text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const id = useId();
  const ask = needsInput(option), what = wanted(option), value = text.trim();
  if (open) return <form className={styles.choice} onSubmit={e => {e.preventDefault(); if (value && !busy) onPick(`${option}: ${value}`);}}>
    <label htmlFor={id}>{what ? `Which ${what}?` : option}</label>
    <div><input id={id} autoFocus value={text} maxLength={200} disabled={busy} onChange={e => setText(e.target.value)}
      onKeyDown={e => {if (e.key === "Escape") setOpen(false);}} placeholder={what ? `Type the ${what}` : "Type what you meant"}/>
      <button type="submit" disabled={!value || busy}>Use this <ArrowRight size={13}/></button></div>
  </form>;
  return <button type="button" disabled={busy} title={option} onClick={() => ask ? setOpen(true) : onPick(option)}>
    {label ? <><b>{label}</b><small>{option}</small></> : option}
    {ask ? <Pencil size={12}/> : <ArrowRight size={label ? 14 : 12}/>}
  </button>;
}
