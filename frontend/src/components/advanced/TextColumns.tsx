"use client";

import { useState, type ReactNode } from "react";
import { advanced, getAnswer } from "@/lib/advanced";
import styles from "./advanced.module.css";

export async function preselect(id: string, question: string, fallback: string) {
  const [options, answer] = await Promise.all([
    advanced.suggest(id, {}).catch(() => null),
    question.trim() ? getAnswer(id, question).catch(() => null) : null,
  ]);
  const selected = answer?.status === "answered" ? answer : null;
  const numeric = selected?.suggestion?.column_roles.value ?? selected?.suggestion?.column_roles.y ?? options?.value ?? fallback;
  const groups = options?.columns.filter(c => !c.derived && c.name !== numeric && c.levels >= 2 && c.levels <= 16 &&
    (c.type === "category" || c.type === "yes/no" || c.type === "place")) ?? [];
  const group = groups.find(c => c.name === selected?.group) ?? groups.find(c => c.weekday) ?? groups[0];
  return { numeric, group: group?.name ?? "" };
}

export function TextQuestion({ value, change, disabled }: {
  value: string; change: (value: string) => void; disabled: boolean;
}) {
  return (
    <label className={styles.question}>
      Your question (optional)
      <input maxLength={400} value={value} disabled={disabled}
        placeholder="What would you like to know about these rows?"
        onChange={e => change(e.target.value)} />
    </label>
  );
}

export function TextColumns({ numeric, group, className, children }: {
  numeric: string; group: string; className: string; children: ReactNode;
}) {
  const [manual, setManual] = useState(false);
  if (manual || !numeric) return <div className={className}>{children}</div>;
  return (
    <div className={styles.root}>
      We’ll {group ? "compare" : "explore"} <b>{numeric}</b>{group && <> by <b>{group}</b></>}.{" "}
      <button type="button" className={styles.ghostBtn} onClick={() => setManual(true)}>Change</button>
    </div>
  );
}
