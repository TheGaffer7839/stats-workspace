import {Suspense} from "react";
import Start from "./Start";

export const metadata = {
  title: "Breakpoint · Find what changes the answer",
  description: "Compare real evidence and see when your decisions change.",
};

export default function Page({searchParams}: {searchParams: Promise<{q?: string}>}) {
  return <Suspense fallback={<p>Opening your question…</p>}><Entry searchParams={searchParams} /></Suspense>;
}

async function Entry({searchParams}: {searchParams: Promise<{q?: string}>}) {
  const {q} = await searchParams;
  return <Start key={typeof q === 'string' ? q : ''} initial={typeof q === "string" ? q.slice(0,400).trim() : ""} />;
}
