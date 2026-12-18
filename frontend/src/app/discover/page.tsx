import { Suspense } from "react";
import DiscoveryPage from "./DiscoveryPage";

export const metadata = {
  title: "Find evidence · Breakpoint",
  description: "Find, inspect and confirm a public dataset before calculating.",
};

type DiscoveryParams = Promise<{ q?: string | string[] }>;

async function DiscoveryWithQuestion({ searchParams }: { searchParams: DiscoveryParams }) {
  const params = await searchParams;
  return <DiscoveryPage initial={typeof params.q === "string" ? params.q.slice(0, 400) : ""} />;
}

export default function Page({ searchParams }: { searchParams: DiscoveryParams }) {
  return (
    <Suspense fallback={<main role="status" aria-live="polite" style={{ padding: "2rem" }}>Loading evidence workspace…</main>}>
      <DiscoveryWithQuestion searchParams={searchParams} />
    </Suspense>
  );
}
