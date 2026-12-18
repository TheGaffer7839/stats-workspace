"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CircleAlert,
  Database,
  Info,
  LoaderCircle,
  Pin,
  Radio,
} from "lucide-react";
import Brand from "./Brand";
import { SourceInstrument } from "./SourceInstrument";
import { AdvancedPanel } from "@/components/advanced/AdvancedPanel";
import { loadSourceSnapshot, type SourceSnapshot } from "@/lib/catalogue";
import styles from "./source.module.css";

/**
 * A snapshot is the receipt of a fetch: what was asked, where the rows came
 * from, and the exact grid the server computed. The workbench below only
 * looks the slider's value up in that grid — it never recomputes statistics.
 */
function Provenance({ snap }: { snap: SourceSnapshot }) {
  const e = snap.entry;
  return (
    <section className={styles.card} aria-label="Source">
      <h2 className={styles.cardTitle}>
        <Database size={14} /> Source
      </h2>
      {e ? (
        <dl className={styles.prov}>
          <dt>Publisher</dt>
          <dd>{e.provenance.publisher}</dd>
          <dt>Endpoint</dt>
          <dd>
            <a href={e.provenance.url} target="_blank" rel="noopener noreferrer">
              {e.provenance.url.split("/").slice(0, 3).join("/")}
              <ArrowUpRight size={11} />
            </a>
          </dd>
          <dt>Refresh</dt>
          <dd>{e.provenance.refresh}</dd>
          <dt>License</dt>
          <dd>{e.provenance.license}</dd>
          {e.provenance.snapshot && (
            <>
              <dt>Snapshot</dt>
              <dd>{e.provenance.snapshot}</dd>
            </>
          )}
          {e.provenance.definitions && (
            <>
              <dt>Definitions</dt>
              <dd>{e.provenance.definitions}</dd>
            </>
          )}
        </dl>
      ) : snap.origin === "demo" ? (
        <p className={styles.prov} style={{ marginTop: 0, display: "block" }}>
          Offline demo — 120 synthetic students from demo/students.csv. No
          model and no network were used; every number below was computed by
          Python on this server.
        </p>
      ) : (
        <p className={styles.prov} style={{ marginTop: 0 }}>
          Pasted table — no external source was contacted. Every value is
          exactly what was pasted, converted by Python, nothing fetched or
          filled in.
        </p>
      )}
    </section>
  );
}

export default function SourcePage() {
  const [snap, setSnap] = useState<SourceSnapshot | "missing" | null>(null);
  const [dsId, setDsId] = useState("");

  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("ds") ?? "";
    setDsId(id);
    if (!id) {
      setSnap("missing");
      return;
    }
    setSnap(loadSourceSnapshot(id) ?? "missing");
  }, []);

  let body: React.ReactNode;
  if (snap === null) {
    body = (
      <div className={styles.boot} role="status">
        <LoaderCircle className={styles.spin} size={17} />
        Loading your fetched data…
      </div>
    );
  } else if (snap === "missing") {
    body = (
      <div className={styles.boot}>
        No snapshot for this link in this browser session. Snapshots are
        kept in sessionStorage — start from the home page: open a source and
        the link works for the rest of this visit.{" "}
        <Link href="/">Go to the home page</Link>
      </div>
    );
  } else {
    const e = snap.entry;
    body = (
      <>
        <div className={styles.sourceState}>
          {e ? (
            e.kind === "live" ? (
              <span>
                <i className={styles.dot} /> Catalogue · live free endpoint
              </span>
            ) : (
              <span>
                <i className={`${styles.dot} ${styles.dotPinned}`} /> Catalogue
                · pinned snapshot
              </span>
            )
          ) : snap.origin === "demo" ? (
            <span>
              <i className={`${styles.dot} ${styles.dotPinned}`} /> Offline
              demo · synthetic data
            </span>
          ) : (
            <span>
              <i className={`${styles.dot} ${styles.dotPinned}`} /> Pasted
              table
            </span>
          )}
          <span>·</span>
          <span>
            {snap.profile.n.toLocaleString("en-US")} rows · dataset{" "}
            {dsId.slice(0, 8)}
          </span>
        </div>
        <h1 className={styles.questTitle}>
          {snap.question ?? e?.name ?? "Your pasted table"}
        </h1>
        {snap.why && <p className={styles.why}>{snap.why}</p>}

        {snap.sufficiency && !snap.sufficiency.ok && (
          <div className={styles.banner}>
            <Info size={16} />
            <span>
              <b>Sparse data.</b> {snap.sufficiency.note} Conclusions drawn
              below are weaker than the minimum standard — check the intervals
              before citing them.
            </span>
          </div>
        )}

        <Provenance snap={snap} />

        {snap.analysis_error && (
          <div className={styles.errorCard}>
            <CircleAlert size={17} />
            <div>
              <b>No grid for this source.</b>
              <p>{snap.analysis_error}</p>
              <p>
                Try a different question, or{" "}
                <Link href="/text">paste a table with a numeric column</Link>{" "}
                and pick the columns yourself.
              </p>
            </div>
          </div>
        )}

        {snap.analysis && !snap.analysis_error && (
          <SourceInstrument grid={snap.analysis} units={snap.units} />
        )}

        <AdvancedPanel
          datasetId={snap.dataset_id}
          sessionId={snap.session_id}
          entryId={e?.id ?? null}
          numeric={snap.analysis?.numeric ?? null}
          defaultOpen={snap.origin === "demo"}
        />

        <div className={styles.links}>
          <Link href="/">← New question</Link>
          {e?.id === "football-pl-2015-16" && (
            <Link href="/investigate">
              Open the full football workbench <ArrowUpRight size={13} />
            </Link>
          )}
          <Link href="/lab">
            Open the analysis lab <ArrowUpRight size={13} />
          </Link>
        </div>
        <p className={styles.fineprint}>
          Every number on this page was computed by the server for all{" "}
          {snap.analysis?.points.length ?? 0} cutoffs at once; moving the slider
          only looks up and blends the two exact points around it. Nothing here
          is estimated, rounded for effect, or fetched on the fly.
        </p>
      </>
    );
  }

  return (
    <main className={styles.page}>
      <a className="bp-skip" href="#source-content">Skip to source</a>
      <header className={styles.topbar}>
        <Brand />
        <div className={styles.topActions}>
          <Link href="/">New question</Link>
          <Link href="/lab">
            Analysis lab <ArrowUpRight size={14} />
          </Link>
        </div>
      </header>
      <div className={styles.workspace} id="source-content" tabIndex={-1}>
        {body}
      </div>
    </main>
  );
}