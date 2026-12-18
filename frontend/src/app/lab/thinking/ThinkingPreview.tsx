"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import Brand from "../../Brand";
import {
  THINKING_STEPS,
  ThinkingMazeLive,
  emitThinking,
  resetThinking,
  type ThinkingStepId,
} from "@/components/thinking";
import styles from "../../start.module.css";

/**
 * Preview of the thinking labyrinth, fed through the same progress events a
 * planner uses (emitThinking). Not linked from the app. ?run=1 starts a run,
 * &fail=<step> stops it at that step.
 */
export default function ThinkingPreview() {
  const timers = useRef<number[]>([]);
  const [running, setRunning] = useState(false);

  function clear() {
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
  }

  function run(failAt?: ThinkingStepId, pace = 1700) {
    clear();
    resetThinking();
    setRunning(true);
    let t = 300;
    for (const s of THINKING_STEPS) {
      const at = t;
      timers.current.push(window.setTimeout(() => emitThinking({ step: s.id, status: "active" }), at));
      if (s.id === failAt) {
        timers.current.push(window.setTimeout(() => {
          emitThinking({ step: s.id, status: "failed", message: "Only 3 rows matched, and at least 10 are needed to compare. A longer date range or another source would answer it." });
          setRunning(false);
        }, at + pace));
        return;
      }
      t += pace;
      timers.current.push(window.setTimeout(() => emitThinking({ step: s.id, status: "done" }), t));
      t += 250;
    }
    timers.current.push(window.setTimeout(() => setRunning(false), t));
  }

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    if (q.get("run") === "1") {
      const fail = q.get("fail");
      const id = window.setTimeout(() => run(THINKING_STEPS.find((s) => s.id === fail)?.id), 0);
      return () => { window.clearTimeout(id); clear(); };
    }
    return clear;
  }, []);

  return (
    <main className={styles.page}>
      <header className={styles.header}><Brand /><nav><Link href="/">New question</Link></nav></header>
      <div className={styles.body}>
        <section className={styles.hero}>
          <ThinkingMazeLive size="lg" fallback={{ step: "understand", status: "active" }} />
          <div className={styles.ctaRow} style={{ justifyContent: "center", marginTop: 22 }}>
            <button className={styles.ctaPrimary} disabled={running} onClick={() => run()}>Run all steps</button>
            <button className={styles.ctaGhost} disabled={running} onClick={() => run("check")}>Run, stop at “check”</button>
          </div>
        </section>
      </div>
    </main>
  );
}
