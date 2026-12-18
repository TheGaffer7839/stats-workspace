import { Workspace } from "@/components/Workspace";
import Link from "next/link";
import Brand from "../Brand";
import styles from "../start.module.css";

export default function HomePage() {
  if (process.env.BREAKPOINT_PUBLIC_DEMO === "1") {
    return <main className={styles.page}><header className={styles.header}><Brand/><nav><Link href="/">New question</Link></nav></header><div className={styles.body}><section className={styles.heroCopy}><h1>Analysis lab</h1><p>The advanced CSV analysis lab is available in a private local workspace. The public demo focuses on evidence-backed interactive decisions, without exposing private datasets or the statistical API.</p><Link href="/investigate">Open an investigation →</Link></section></div></main>;
  }
  return <Workspace />;
}
