export type Verdict = "supported" | "contradicted" | "mixed" | "inconclusive";
export interface LiveSource {title: string; url: string}
export interface DataTable {columns: string[]; rows: (string | number | null)[][]; records?: boolean}
/** dig: the dig's whole answer, kept on disk so nothing it found is thrown away; data: the rows it computed on. */
/** pending: a newer run that disagreed, held back until another run agrees with it. */
export interface LiveFinding {
  verdict: Verdict; text: string; open: string[]; sources: LiveSource[]; data?: DataTable | null; dig?: unknown;
  checked?: string; pending?: {verdict: Verdict; count: number; at: string} | null;
}
/** One trending topic. Opinions are counts only: no post text or usernames ever reach the page. */
export interface LiveTopic {
  topic: string; claim: string; agree: number; n: number; platforms: string[];
  state: "done" | "checking" | "waiting"; finding: LiveFinding | null;
  /** One row per labelled post: platform, label, date and counts. Never text, authors or links. */
  posts: DataTable | null;
}
export interface LiveFeed {updated: string | null; topics: LiveTopic[]}
