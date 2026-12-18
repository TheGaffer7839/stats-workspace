import Investigation from "./Investigation";

export const metadata = {
  title: "Breakpoint · Find what changes the answer",
  description:
    "OpenUI-composed evidence investigations: move the cutoff and the weighting to see where a claim weakens, disappears or reverses.",
};

export default function HomePage() {
  return <Investigation />;
}
