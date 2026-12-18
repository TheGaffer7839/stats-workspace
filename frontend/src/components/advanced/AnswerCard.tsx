"use client";

import { useEffect, useState } from "react";
import { getAnswer, type Answer } from "@/lib/advanced";
import { ResultView } from "./AdvancedPanel";
import styles from "./advanced.module.css";

type Props = { datasetId: string; question: string; lab?: boolean };

export function AnswerCard(props: Props) {
  return <AnswerBody key={JSON.stringify([props.datasetId, props.question])} {...props} />;
}

function AnswerBody({ datasetId, question, lab }: Props) {
  const [answer, setAnswer] = useState<Answer>();
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    getAnswer(datasetId, question).then(
      (response) => { if (active) setAnswer(response); },
      () => { if (active) setError(true); }
    );
    return () => { active = false; };
  }, [datasetId, question]);

  return (
    <section className={[styles.root, lab ? styles.lab : ""].join(" ")} aria-label="Answer" aria-live="polite">
      <div className={styles.panel}>
        <div className={styles.eyebrow}>{answer?.status === "missing" ? "What’s missing" : "Answer"}</div>
        {!answer ? (
          <p className={styles.sub}>{error ? "Could not load the answer. Try again or choose a method in Advanced." : "Checking the observations…"}</p>
        ) : (
          <h2 className={styles.lead}>{answer.headline}</h2>
        )}
        {answer?.status === "answered" && (
          <>
            <ResultView result={answer.result} suggestion={answer.suggestion} unit={answer.unit} />
            <details>
              <summary className={styles.toggle}>How this was computed</summary>
              <p className={styles.sub}>{answer.suggestion.tells}</p>
              {answer.suggestion.derive?.levels && (
                <p className={styles.sub}>Only rows for {answer.suggestion.derive.levels.slice(1).join(" and ")} were compared.</p>
              )}
              <div className={styles.chips}>
                <span className={styles.methodTag}>{answer.result.method}</span>
                {Object.entries(answer.suggestion.column_roles).map(([role, name]) => (
                  <span key={role} className={styles.chip}>{role} · {name}</span>
                ))}
              </div>
            </details>
          </>
        )}
      </div>
    </section>
  );
}
