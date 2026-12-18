import { Suspense } from "react";
import DiscoveryPage from "./DiscoveryPage";

export const metadata = {
  title: "Compare options · Breakpoint",
  description: "Compare options and see what the evidence supports.",
};

type DiscoveryParams = Promise<{ q?: string | string[]; auto?: string | string[] }>;

async function DiscoveryWithQuestion({ searchParams }: { searchParams: DiscoveryParams }) {
  const params = await searchParams;
  const initial=typeof params.q === "string" ? params.q.slice(0,400) : "";
  const auto=params.auto==="1";
  return <DiscoveryPage key={JSON.stringify([initial,auto])} initial={initial} auto={auto} />;
}

export default function Page({ searchParams }: { searchParams: DiscoveryParams }) {
  return (
    <Suspense fallback={<main role="status" aria-live="polite" style={{ padding: "2rem" }}>Loading evidence workspace…</main>}>
      <DiscoveryWithQuestion searchParams={searchParams} />
    </Suspense>
  );
}
