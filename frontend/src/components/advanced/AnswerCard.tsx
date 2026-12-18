"use client";

import { useEffect, useState } from "react";
import { ArrowRight, CornerDownRight, LoaderCircle, X } from "lucide-react";
import { followUp, getAnswer, type Answer } from "@/lib/advanced";
import { ResultView } from "./AdvancedPanel";
import { DefaultView, LeaderboardView } from "./ShapeViews";
import { ThinkingMaze } from "@/components/thinking";
import styles from "./advanced.module.css";

type Props = { datasetId: string; question: string; lab?: boolean };

/** A follow-up step: what was typed, and the answer it produced. */
type Step = { text: string; answer: Answer; datasetId: string; question: string };

export function AnswerCard(props: Props) {
  return <AnswerBody key={JSON.stringify([props.datasetId, props.question])} {...props} />;
}

function AnswerBody({ datasetId, question, lab }: Props) {
  const [answer, setAnswer] = useState<Answer>();
  const [error, setError] = useState(false);
  const [steps, setSteps] = useState<Step[]>([]);
  useEffect(() => {
    let active = true;
    getAnswer(datasetId, question).then(
      (response) => { if (active) setAnswer(response); },
      () => { if (active) setError(true); }
    );
    return () => { active = false; };
  }, [datasetId, question]);

  // Follow-ups chain on the last answer that ran; a "missing" one changes nothing.
  const ran = [...steps].reverse().find((s) => s.answer.status === "answered");
  const base = { datasetId: ran?.datasetId ?? datasetId, question: ran?.question ?? question };
  const current = steps.length ? steps[steps.length - 1].answer : answer;

  return (
    <section className={[styles.root, lab ? styles.lab : ""].join(" ")} aria-label="Answer" aria-live="polite">
      <div className={styles.panel}>
        <div className={styles.eyebrow}>{current?.status === "missing" ? "What’s missing" : steps.length ? "Answer · after your follow-up" : "Answer"}</div>
        {!current ? (
          <ThinkingMaze step="compute" status={error ? "failed" : "active"} size="sm" message={error ? "Could not load the answer. Try again or choose a method in Advanced." : undefined} />
        ) : (
          <h2 className={[styles.lead, current.status === "missing" ? styles.missLead : ""].join(" ")}>{current.headline}</h2>
        )}
        {steps.length > 0 && (
          <div className={styles.trail} aria-label="Follow-ups applied">
            {steps.map((s, i) => (
              <span key={i} className={[styles.step, s.answer.status === "missing" ? styles.stepMissing : ""].join(" ")}>
                <CornerDownRight size={12} /> {s.text}
                {s.answer.followup?.label && <small>· {s.answer.followup.label}</small>}
                <button type="button" className={styles.stepX} aria-label={`Undo “${s.text}” and later follow-ups`} onClick={() => setSteps(steps.slice(0, i))}><X size={11} /></button>
              </span>
            ))}
          </div>
        )}
        {current && <AnswerBodyResult answer={current} />}
        {current && <Caveats answer={current} />}
        {answer && (
          <FollowUpBox
            onAsk={async (text) => {
              const res = await followUp(base.datasetId, base.question, text);
              const info = res.followup;
              setSteps((prev) => [...prev, {
                text,
                answer: res,
                datasetId: info?.dataset_id ?? base.datasetId,
                question: info?.question ?? base.question,
              }]);
            }}
          />
        )}
      </div>
      {current?.status === "answered" && !current.view && (
        <DefaultView key={base.datasetId} datasetId={base.datasetId} question={base.question} lab={lab} />
      )}
    </section>
  );
}

function AnswerBodyResult({ answer }: { answer: Answer }) {
  if (answer.status !== "answered") return null;
  if (answer.view === "summary") {
    return (
      <div style={{ overflowX: "auto", marginTop: 12 }}>
        <table style={{ width: "100%", textAlign: "left", borderSpacing: "12px 4px" }}>
          <thead><tr>{answer.table.columns.map(c => <th key={c}>{c.replaceAll("_", " ")}</th>)}</tr></thead>
          <tbody>{answer.table.rows.map((row, i) => (
            <tr key={i}>{row.map((v, j) => <td key={j}>{typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 4 }) : v ?? "—"}</td>)}</tr>
          ))}</tbody>
        </table>
      </div>
    );
  }
  if (answer.view === "leaderboard") {
    return <div style={{ marginTop: 12 }}><LeaderboardView data={answer.leaderboard} /></div>;
  }
  return (
    <>
      <ResultView result={answer.result} suggestion={answer.suggestion} unit={answer.unit} />
      <details>
        <summary className={styles.toggle}>How this was computed</summary>
        <p className={styles.sub}>{answer.suggestion.tells}</p>
        {answer.suggestion.derive?.levels && (
          <p className={styles.sub}>Only rows for {answer.suggestion.derive.levels.slice(1).join(" and ")} were compared.</p>
        )}
        {answer.followup?.source && (
          <p className={styles.sub}>Your follow-up was read by {answer.followup.source === "rules" ? "fixed rules" : "the language model, then checked against the real columns and values"}.</p>
        )}
        <div className={styles.chips}>
          <span className={styles.methodTag}>{answer.result.method}</span>
          {Object.entries(answer.suggestion.column_roles).map(([role, name]) => (
            <span key={role} className={styles.chip}>{role} · {name}</span>
          ))}
        </div>
      </details>
    </>
  );
}

/** Caveats the result view does not already list (follow-up notes, ranking notes). */
function Caveats({ answer }: { answer: Answer }) {
  if (answer.status !== "answered") return null;
  const shown = new Set(answer.view ? [] : answer.suggestion.caveats);
  const extra = answer.caveats.filter((c) => !shown.has(c));
  if (!extra.length) return null;
  return <ul className={styles.caveats}>{extra.map((c) => <li key={c}>{c}</li>)}</ul>;
}

/** "how about defensively?", "only weekends", "not too spicy" → one checked change. */
export function FollowUpBox({ onAsk }: { onAsk: (text: string) => Promise<void> }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function ask(value: string) {
    const t = value.trim();
    if (t.length < 2 || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onAsk(t);
      setText("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not apply that follow-up.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className={styles.follow}>
      <form className={styles.followForm} onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
        <label htmlFor="follow-up" className="sr-only">Follow-up on the same data</label>
        <input id="follow-up" name="followup" autoComplete="off" maxLength={200} disabled={busy}
               placeholder="Follow up on the same data: “only weekends”, “without Saturday”, “by month”…"
               value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className={styles.followBtn} disabled={busy || text.trim().length < 2}>
          {busy ? <LoaderCircle size={14} className={styles.spin} /> : null} Ask <ArrowRight size={14} />
        </button>
      </form>
      {error && <div className={styles.err}>{error}</div>}
    </div>
  );
}
