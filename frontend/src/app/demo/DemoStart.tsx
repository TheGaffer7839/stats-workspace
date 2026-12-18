"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LoaderCircle } from "lucide-react";
import { advanced } from "@/lib/advanced";
import { saveSourceSnapshot, type SourceSnapshot } from "@/lib/catalogue";
import styles from "../source.module.css";

/**
 * Stores the synthetic students table on the server (no model, no network),
 * keeps the receipt in sessionStorage like a catalogue fetch, and opens the
 * normal answer page with Advanced mode already open.
 */
export default function DemoStart() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    advanced
      .demo()
      .then((d) => {
        if (cancelled) return;
        saveSourceSnapshot({
          origin: "demo",
          entry: null,
          question: d.question,
          why: d.why,
          dataset_id: d.dataset_id,
          session_id: d.session_id,
          dataset_hash: d.dataset_hash,
          source: d.source,
          units: d.units,
          profile: d.profile as SourceSnapshot["profile"],
          sufficiency: null,
          analysis: d.analysis as SourceSnapshot["analysis"],
          analysis_error: d.analysis_error,
          meta: d.meta,
        });
        router.replace("/source?ds=" + d.dataset_id);
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : "The demo could not start."));
    return () => {
      cancelled = true;
    };
  }, [router]);

  return (
    <main className={styles.page}>
      <div className={styles.boot} role="status">
        {error ? (
          <>
            {error} <Link href="/">Go to the home page</Link>
          </>
        ) : (
          <>
            <LoaderCircle className={styles.spin} size={17} />
            Opening the offline demo…
          </>
        )}
      </div>
    </main>
  );
}
