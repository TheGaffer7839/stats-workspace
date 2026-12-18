import Start from "./Start";

export const metadata = {
  title: "Breakpoint · Find what changes the answer",
  description: "Compare real evidence and see when your decisions change.",
};

export default async function HomePage({searchParams}: {searchParams: Promise<{q?: string}>}) {
  const {q} = await searchParams;
  return <Start initial={typeof q === "string" ? q.slice(0,400).trim() : ""} />;
}
