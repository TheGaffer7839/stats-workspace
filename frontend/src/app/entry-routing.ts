export const caseQuestions = {
  subscriptions: "When is an annual Nintendo Switch Online membership cheaper than monthly or quarterly? (US)",
  airline: "Historical airline data: which was more punctual, AA (Alaska Airlines) or AW (America West), across five cities?",
} as const;
export function readEntry(search: string) {
  const params = new URLSearchParams(search);
  const key = params.get("case");
  const q = params.get("q")?.trim().slice(0,400);
  if (key === "subscriptions" || key === "airline") return { kind: key, question: caseQuestions[key] } as const;
  if (key === "baseball") return { kind: "baseball" } as const;
  if (q && q.length >= 3) return { kind: "question", question: q } as const;
  return { kind: "football" } as const;
}
export function entryHref(mode: "comparison"|"ownership", question: string) {
  const q = question.trim().slice(0,400);
  return (mode==="ownership"?"/decision?product=":"/investigate?q=") + encodeURIComponent(q);
}
