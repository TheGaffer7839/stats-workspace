export type Verdict = "supported" | "contradicted" | "mixed" | "inconclusive";
export interface LiveSource {title: string; url: string}
export interface LiveFinding {verdict: Verdict; text: string; open: string[]; sources: LiveSource[]}
/** One trending topic. Opinions are counts only: no post text or usernames ever reach the page. */
export interface LiveTopic {
  topic: string; claim: string; agree: number; n: number; platforms: string[];
  state: "done" | "checking" | "waiting"; finding: LiveFinding | null;
}
export interface LiveFeed {updated: string | null; topics: LiveTopic[]}
