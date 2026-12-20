"use client";
import {useState} from "react";
import {ChevronDown} from "lucide-react";
import type {Next, Reading} from "@/lib/brain";
import {AnswerCard, type AskState} from "./AskPanel";
import Suggestions from "./Suggestions";
import styles from "./earlier.module.css";

type Ask = (question: string, previous?: Pick<Reading, "question">) => void;

/** Earlier answers of this investigation. They stay, whole, until the investigation is closed. */
export default function Earlier({past, busy, onAsk, onOpen}: {
  past: AskState[]; busy: boolean; onAsk: Ask; onOpen: (next: Next, question: string) => Promise<void>;
}) {
  if (!past.length) return null;
  return <section className={styles.earlier} aria-label="Earlier in this investigation" data-testid="earlier">
    <h3>Earlier in this investigation</h3>
    {past.map(turn => <Turn key={turn.question} turn={turn} busy={busy} onAsk={onAsk} onOpen={onOpen}/>)}
  </section>;
}

function Turn({turn, busy, onAsk, onOpen}: {turn: AskState; busy: boolean; onAsk: Ask; onOpen: (next: Next, question: string) => Promise<void>}) {
  const [open, setOpen] = useState(false);
  const [problem, setProblem] = useState("");
  const answer = turn.answer;
  if (!answer || answer.status === "analysis") return null;
  const previous = turn.reading ?? {question: turn.question};
  return <article className={styles.turn} data-open={open || undefined}>
    <button type="button" className={styles.top} aria-expanded={open} onClick={() => setOpen(o => !o)}>
      <span><b>{turn.question}</b>{!open && <small>{answer.layers?.headline || answer.line}</small>}</span><ChevronDown size={17}/></button>
    {open && <div className={styles.body}>
      <AnswerCard question={turn.question} reading={turn.reading} answer={answer} source={turn.source} busy={busy} alternatives={[]}
        onPick={option => onAsk(option, previous)} onOffer={q => onAsk(q, previous)} onFollowUp={q => onAsk(q, previous)}
        onOpen={next => {setProblem(""); onOpen(next, turn.question).catch(e => setProblem(e instanceof Error ? e.message : "Could not open."));}}/>
      {problem && <p role="alert">{problem}</p>}
      <Suggestions claim={turn.question} digging={busy || answer.status !== "answered" || answer.kind === "clarify" || Boolean(turn.reading?.blocking)} onDig={q => onAsk(q)}/>
    </div>}
  </article>;
}
