"use client";

import { useEffect, useState } from "react";
import { CornerDownRight, X } from "lucide-react";
import { followUp, getAnswer, type Answer, type AdjustChange } from "@/lib/advanced";
import { ResultView } from "./AdvancedPanel";
import { DefaultView, LeaderboardView } from "./ShapeViews";
import AdjustPanel from "./AdjustPanel";
import { ThinkingMaze } from "@/components/thinking";
import styles from "./advanced.module.css";

type Props = { datasetId: string; question: string; lab?: boolean; onAdjustedChange?: (adjusted: boolean) => void };

/** A follow-up step: what was typed, and the answer it produced. */
type Step = { text: string; answer: Answer; datasetId: string; question: string };

export function AnswerCard(props: Props) {
  return <AnswerBody key={JSON.stringify([props.datasetId, props.question])} {...props} />;
}

function AnswerBody({ datasetId, question, lab, onAdjustedChange }: Props) {
  const [answer, setAnswer] = useState<Answer>();
  const [error, setError] = useState(false);
  const [steps, setSteps] = useState<Step[]>([]);
  const [adjusting,setAdjusting] = useState(false);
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
  const adjusted = !!ran;
  useEffect(() => { onAdjustedChange?.(adjusted); }, [adjusted, onAdjustedChange]);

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
                <button type="button" className={styles.stepX} aria-label={`Undo “${s.text}” and later follow-ups`} disabled={adjusting} onClick={() => setSteps(steps.slice(0, i))}><X size={11} /></button>
              </span>
            ))}
          </div>
        )}
        {current && <AnswerBodyResult answer={current} />}
        {current && <Caveats answer={current} />}
        {answer && (
          <AdjustPanel datasetId={base.datasetId} busy={adjusting}
            onApply={async (text, change?: AdjustChange) => {
              setAdjusting(true);
              try {
              const res = await followUp(base.datasetId, base.question, text, change, ran?.answer.followup?.selection);
              const info = res.followup;
              setSteps((prev) => [...prev, {
                text,
                answer: res,
                datasetId: info?.dataset_id ?? base.datasetId,
                question: info?.question ?? base.question,
              }]);
              } finally { setAdjusting(false); }
            }}
          />
        )}
      </div>
      {current?.status === "answered" && !current.view && !steps.some(s => s.answer.status === "answered" && (s.answer.followup?.change?.kind === "measure" || s.answer.followup?.change?.kind === "group")) && (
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
          <p className={styles.sub}>Your follow-up was read by {answer.followup.source === "control" ? "your selected control" : answer.followup.source === "rules" ? "fixed rules" : "the language model, then checked against the real columns and values"}.</p>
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
