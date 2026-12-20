import {after, connection} from "next/server";
import type {DataTable, LiveFeed, LiveTopic} from "@/app/live/types";
import {check, findingFor, isChecking, RECHECK_MS, reserve} from "./verdicts";

const FEED = process.env.LIVE_FEED_URL ?? "http://127.0.0.1:8500";
/** Fewer opinions than this say nothing about what people think. Same floor as the live investigation's own runs. */
const MIN_OPINIONS = 50;

interface RawTopic {topic?: unknown; claim?: unknown; share_agree?: unknown; n?: unknown; platforms?: unknown; posts?: unknown}

const POST_COLUMNS = ["platform", "label", "posted_at", "likes", "comments", "reposts", "views"];

/** Each post as numbers and short labels only; anything else in the feed is dropped. */
function posts(value: unknown): DataTable | null {
  const t = value as {columns?: unknown; rows?: unknown} | null;
  if (!t || !Array.isArray(t.columns) || !Array.isArray(t.rows)) return null;
  const at = POST_COLUMNS.map(c => (t.columns as unknown[]).indexOf(c));
  if (at.some(i => i < 0)) return null;
  const rows = t.rows.filter(Array.isArray).slice(0, 5000).map(r => at.map((i, k) => {
    const v = (r as unknown[])[i];
    if (k < 3) return typeof v === "string" && v.length <= 40 ? v : null;
    return typeof v === "number" && Number.isFinite(v) ? v : null;
  }));
  return rows.length ? {columns: POST_COLUMNS, rows, records: true} : null;
}

/** Trending topics plus what the dig found. Only named fields pass through, so post text can never leak. */
export async function GET(request: Request) {
  await connection();
  let raw: {generated_at?: unknown; topics?: RawTopic[]};
  try {
    const response = await fetch(FEED + "/pulse", {cache: "no-store", signal: AbortSignal.timeout(8000)});
    if (!response.ok) throw new Error(String(response.status));
    raw = await response.json();
  } catch {
    return Response.json({error: "No live investigation right now."}, {status: 503, headers: {"Cache-Control": "no-store"}});
  }
  const topics: LiveTopic[] = [];
  for (const t of raw.topics ?? []) {
    if (typeof t.topic !== "string" || typeof t.claim !== "string" || t.claim.length < 3 || t.claim.length > 400) continue;
    if (typeof t.n !== "number" || typeof t.share_agree !== "number" || t.n < MIN_OPINIONS) continue;
    const finding = await findingFor(t.claim);
    topics.push({topic: t.topic, claim: t.claim, n: t.n, agree: Math.round(t.share_agree * t.n),
      platforms: Array.isArray(t.platforms) ? t.platforms.filter(p => typeof p === "string") : [],
      state: finding ? "done" : "waiting", finding, posts: posts(t.posts)});
  }
  const next = new URL(request.url).searchParams.has("snapshot") ? null : reserve(topics.filter(t => !t.finding?.sources.length || !t.finding.dig
    || Date.now() - Date.parse(t.finding.checked ?? "") > RECHECK_MS || !t.finding.checked).map(t => t.claim));
  if (next) after(() => check(next));
  for (const t of topics) if (isChecking(t.claim)) t.state = "checking";
  const feed: LiveFeed = {updated: typeof raw.generated_at === "string" ? raw.generated_at : null, topics};
  return Response.json(feed, {headers: {"Cache-Control": "no-store"}});
}
