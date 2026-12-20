import {mkdir, readFile, rename, writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import type {DataTable, LiveFinding, LiveSource, Verdict} from "@/app/live/types";
import {hold} from "./hold";

/**
 * The dig takes minutes, so each claim is checked once and its finding kept on disk.
 * One claim at a time. A check that failed, or came back with no sources at all, is tried again after an hour.
 */
const FILE = process.env.LIVE_VERDICTS_FILE ?? path.join(os.tmpdir(), "breakpoint-live-verdicts.json");
const DIG = process.env.LIVE_DIG_URL ?? process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const RETRY_MS = 3600_000;
/** A standing verdict is looked at again this often; the hold rule decides whether it changes. */
export const RECHECK_MS = 6 * 3600_000;
const VERDICTS: Verdict[] = ["supported", "contradicted", "mixed", "inconclusive"];

let store: Record<string, LiveFinding> | null = null;
let running: string | null = null;
const failedAt = new Map<string, number>();

async function load() {
  if (!store) {
    try {store = JSON.parse(await readFile(FILE, "utf8")) as Record<string, LiveFinding>;}
    catch {store = {};}
  }
  return store;
}

export async function findingFor(claim: string): Promise<LiveFinding | null> {
  const found = (await load())[claim];
  if (!found) return null;
  const {dig, ...shown} = found;  // the whole answer stays on disk; the page gets the verdict and the rows
  return {...shown, data: shown.data ?? null, dig: dig ? true : undefined};
}

export function isChecking(claim: string) {return running === claim;}

/** Reserve the next claim that still needs a check. Null when one is already running or none is due. */
export function reserve(claims: string[]): string | null {
  if (running) return null;
  const next = claims.find(c => Date.now() - (failedAt.get(c) ?? -Infinity) > RETRY_MS) ?? null;
  running = next;
  return next;
}

async function post(route: string, body: unknown): Promise<Record<string, unknown>> {
  const response = await fetch(DIG + route, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    cache: "no-store", signal: AbortSignal.timeout(290_000),
  });
  if (!response.ok) throw new Error(`${route} ${response.status}`);
  return await response.json();
}

function safeUrl(value: unknown): string | null {
  try {
    const url = new URL(String(value));
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {return null;}
}

export function toFinding(answer: Record<string, unknown>): LiveFinding | null {
  if (typeof answer.line !== "string" || !answer.line) return null;
  if (answer.status !== "answered" && answer.status !== "missing") return null;
  const verdict = answer.status === "answered" && VERDICTS.includes(answer.verdict as Verdict)
    ? answer.verdict as Verdict : "inconclusive";
  const sources: LiveSource[] = [];
  for (const q of [...(answer.quotes as {title?: string; url?: string}[] ?? []),
    ...(answer.references as {name?: string; url?: string}[] ?? []).map(r => ({title: r.name, url: r.url}))]) {
    const url = safeUrl(q.url);
    if (url && q.title && !sources.some(s => s.url === url)) sources.push({title: q.title, url});
  }
  // The sources are listed on their own, so their long titles come out of the sentence.
  let text = answer.line;
  for (const s of sources) text = text.replaceAll(` (${s.title})`, "");
  text = text.replaceAll(/\.{2,}(?=\s|$)/g, ".");
  const unsettled = "Not settled by the evidence found: ";
  const open = (answer.caveats as string[] ?? []).filter(c => c.startsWith(unsettled))
    .flatMap(c => c.slice(unsettled.length).replace(/\.$/, "").split("; "));
  return {verdict, text, open, sources, data: table(answer.data), dig: answer};
}

/** The rows the dig computed on, only when they are a real table. */
export function table(value: unknown): DataTable | null {
  const t = value as {columns?: unknown; rows?: unknown} | null;
  if (!t || !Array.isArray(t.columns) || !Array.isArray(t.rows) || !t.rows.length) return null;
  const columns = t.columns.map(String);
  const rows = t.rows.filter((r): r is (string | number | null)[] => Array.isArray(r) && r.length === columns.length);
  return rows.length ? {columns, rows: rows.slice(0, 5000)} : null;
}

/** Run one reserved claim through the dig and keep what it found. */
export async function check(claim: string) {
  try {
    const read = await post("/brain/interpret", {question: claim, answer_first: true});
    let answer = read.answer as Record<string, unknown> | undefined;
    if (!answer) {
      if ((read.reading as {blocking?: boolean}).blocking) throw new Error("The dig could not read this claim");
      const source = await post("/brain/source", {question: claim, reading: read.reading, decision_id: read.decision_id});
      answer = await post("/brain/answer", {source_id: source.source_id});
    }
    const finding = toFinding(answer);
    if (!finding) throw new Error("The dig returned no finding");
    if (!finding.sources.length) {
      failedAt.set(claim, Date.now());
      finding.text = "The dig found nothing that measures this yet. It will look again.";
    }
    const all = await load();
    // Hold the read: a single run that disagrees is noted; the verdict moves only when runs keep agreeing.
    all[claim] = hold(all[claim], finding);
    await mkdir(path.dirname(FILE), {recursive: true});
    await writeFile(FILE + ".tmp", JSON.stringify(all, null, 1));
    await rename(FILE + ".tmp", FILE);
  } catch (e) {
    failedAt.set(claim, Date.now());
    console.error("live investigation:", e instanceof Error ? e.message : e);
  } finally {
    running = null;
  }
}
