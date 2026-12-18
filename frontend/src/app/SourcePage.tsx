"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CircleAlert,
  ChevronDown,
  Database,
  Info,
  LoaderCircle,
} from "lucide-react";
import Brand from "./Brand";
import { ReceiptTrail, type Receipt } from "./EvidenceInstruments";
import { SourceWorkbench } from "./SourceWorkbench";
import EntityComparison from "./EntityComparison";
import { AnswerCard } from "@/components/advanced/AnswerCard";
import { AdvancedPanel } from "@/components/advanced/AdvancedPanel";
import { loadSourceSnapshot, sourceEndpoint, type SourceSnapshot } from "@/lib/catalogue";
import styles from "./source.module.css";

/**
 * A snapshot is the receipt of a fetch: what was asked, where the rows came
 * from, and the exact grid the server computed. The workbench below only
 * looks the slider's value up in that grid — it never recomputes statistics.
 */
export function Provenance({ snap }: { snap: SourceSnapshot }) {
  const e = snap.entry;
  const endpoint = sourceEndpoint(snap.meta?.url)??sourceEndpoint(e?.provenance?.url);
  return (
    <details className={styles.card} aria-label="Source">
      <summary className={styles.sourceSummary}><Database size={16}/> <strong>Source &amp; evidence</strong><span>{e?.provenance.publisher??(snap.origin==="demo"?"Synthetic offline data":snap.origin==="monid"?"Monid-discovered data":"Your pasted table")}</span><ChevronDown size={16}/></summary>
      {e ? (
        <dl className={styles.prov}>
          <dt>Publisher</dt>
          <dd>{e.provenance.publisher}</dd>
          {endpoint && <>
            <dt>Source link</dt>
            <dd>
              <a href={endpoint.href} target="_blank" rel="noopener noreferrer">
                {endpoint.label} <ArrowUpRight size={11} />
              </a>
            </dd>
          </>}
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
      ) : snap.origin === "monid" ? (
        <div><p>{typeof snap.meta.title==="string"?snap.meta.title:"Selected public dataset"} · {String(snap.meta.format??"Table")} {String(snap.meta.table??"")}</p>{endpoint&&<a href={endpoint.href} target="_blank" rel="noopener noreferrer">{endpoint.label} <ArrowUpRight size={12}/></a>}<p>Original source cells were imported after your selection. The source was not independently verified.</p>{Array.isArray(snap.meta.receipts)&&<ReceiptTrail receipts={snap.meta.receipts as Receipt[]}/>}</div>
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
    </details>
  );
}

export default function SourcePage() {
  const [snap, setSnap] = useState<SourceSnapshot | "missing" | null>(null);
  const [adjusted, setAdjusted] = useState(false);
  const [showOriginal, setShowOriginal] = useState(false);
  const onAdjustedChange = useCallback((value: boolean) => {
    setAdjusted(value);
    setShowOriginal(false);
  }, []);
  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      const id = new URLSearchParams(window.location.search).get("ds") ?? "";
      setSnap(id ? loadSourceSnapshot(id) ?? "missing" : "missing");
    });
    return () => { active = false; };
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
          ) : snap.origin === "monid" ? (
            <span><i className={styles.dot}/> Monid · selected source table</span>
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
            {adjusted ? "Original source · " : ""}{snap.profile.n.toLocaleString("en-US")} rows · dataset{" "}
            {snap.dataset_id.slice(0, 8)}
          </span>
        </div>
        <h1 className={styles.questTitle}>
          {snap.question ?? e?.name ?? "Your pasted table"}
        </h1>
        {e?.id === "crypto-markets" && <a href="https://www.coingecko.com/en/api">Data provided by CoinGecko</a>}
        {typeof snap.meta?.notice === "string" && <p className={styles.why}>{snap.meta.notice}</p>}
        {snap.why && <p className={styles.why}>{snap.why}</p>}

        {snap.comparison?<EntityComparison data={snap.comparison} question={snap.question}/>:<>
        {snap.question && <AnswerCard datasetId={snap.dataset_id} question={snap.question} onAdjustedChange={onAdjustedChange} />}

        {adjusted && <div className={styles.card}>
          <button type="button" className={styles.originalToggle} aria-expanded={showOriginal} aria-controls="original-analysis" onClick={() => setShowOriginal(v => !v)}>
            <span>{showOriginal ? "Hide" : "Explore"} original analysis · {snap.profile.n.toLocaleString("en-US")} rows</span><ChevronDown size={16}/>
          </button>
          <p className={styles.why}>The original cutoff and advanced methods use the unadjusted source, not your current answer.</p>
        </div>}
        <div id="original-analysis" hidden={adjusted && !showOriginal}>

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

        {snap.analysis && !snap.analysis.outcome && <p className={styles.why}>Explore the distribution of observed values. The cutoff starts near the median; this is not a trend or causal test.</p>}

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

        {!snap.analysis?.outcome && <AdvancedPanel
          datasetId={snap.dataset_id}
          sessionId={snap.session_id}
          entryId={e?.id ?? null}
          numeric={snap.analysis?.numeric ?? null}
          defaultOpen={snap.origin === "demo"}
        />}

        {snap.analysis && !snap.analysis_error && (
          <>
            {snap.question && <h2 className={styles.cardTitle}>Does it survive a different cutoff?</h2>}
            <SourceWorkbench snap={snap} grid={snap.analysis} />
          </>
        )}

        {snap.analysis?.outcome && <AdvancedPanel
          datasetId={snap.dataset_id}
          sessionId={snap.session_id}
          entryId={e?.id ?? null}
          numeric={snap.analysis?.numeric ?? null}
          defaultOpen={snap.origin === "demo"}
        />}
        </div>
        </>}
        <Provenance snap={snap} />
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
        {snap.analysis&&(!adjusted||showOriginal)&&<p className={styles.fineprint}>
          The original cutoff curve was computed by the server for all{" "}
          {snap.analysis?.points.length ?? 0} cutoffs at once; moving the slider
          selects an actual calculated cutoff. A reversal between samples is a bracket, not an exact observed tie. Nothing here
          is fetched on slider movement.
        </p>}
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
