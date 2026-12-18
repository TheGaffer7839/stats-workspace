import {Suspense} from "react";
import {redirect} from "next/navigation";

const examples: Record<string, string> = {
  subscriptions: "When is an annual Nintendo Switch Online membership cheaper than monthly or quarterly? (US)",
  baseball: "Who had the higher batting average, Derek Jeter or David Justice, 1995–1997?",
  football: "Do teams with higher completed-pass share win more often? (Premier League 2015/16)",
  airlines: "Which airline was more punctual, Alaska Airlines or America West, across five cities?",
};

export default function Page({searchParams}: {searchParams: Promise<{q?: string; case?: string}>}) {
  return <Suspense fallback={<p>Opening your question…</p>}><Entry searchParams={searchParams} /></Suspense>;
}

async function Entry({searchParams}: {searchParams: Promise<{q?: string; case?: string}>}) {
  const params = await searchParams;
  const question = typeof params.q === "string" ? params.q : examples[params.case ?? ""];
  return redirect(typeof question === "string" && question ? "/?q=" + encodeURIComponent(question) : "/");
}
