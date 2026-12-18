"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, ArrowUpRight, LoaderCircle } from "lucide-react";
import type { TextPreview, TextDatasetResponse } from "@/types/result";
import { preselect, TextColumns, TextQuestion } from "@/components/advanced/TextColumns";
import { api } from "@/lib/api";
import {
  catalogue,
  saveSourceSnapshot,
  type CatalogueGrid,
} from "@/lib/catalogue";
import { TextPreviewCard } from "@/components/instruments/TextPreviewCard";
import Brand from "./Brand";
import styles from "./text.module.css";

const isNumericDtype = (dtype: string) =>
  /^(int|float|Int|Float)/i.test(dtype);

/**
 * The public paste path. Clean delimited tables are read by Python without
 * the language model (and without any key); anything messier still goes
 * through the model when one is configured, and is refused clearly when it
 * isn't. Once confirmed, the user picks which columns mean what, and the
 * server builds the exact threshold grid.
 */
export default function TextPage() {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<TextPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [created, setCreated] = useState<TextDatasetResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  // column selection
  const [numeric, setNumeric] = useState("");
  const [group, setGroup] = useState("");
  const [outcome, setOutcome] = useState("");
  const [buildBusy, setBuildBusy] = useState(false);
  const [buildError, setBuildError] = useState<string | null>(null);

  const numericCandidates = useMemo(
    () =>
      created
        ? created.profile.columns.filter((c) =>
            isNumericDtype(created.profile.dtypes[c] ?? "")
          )
        : [],
    [created]
  );
  const canBuild =
    !!created && numeric !== "" && numericCandidates.includes(numeric) &&
    created.profile.n >= 5;

  async function readTable() {
    setError(null);
    setWarning(null);
    setCreated(null);
    setBuildError(null);
    setPreviewBusy(true);
    try {
      const p = await api.previewTextDataset(text);
      setPreview(p);
      if (p.status === "unreadable") {
        setError(
          p.issues.find((i) => i.reason)?.reason ??
            "Nothing readable in that text. A comma, tab or semicolon separated table works best."
        );
      }
    } catch (e) {
      setPreview(null);
      setError(e instanceof Error ? e.message : "Could not read that text.");
    } finally {
      setPreviewBusy(false);
    }
  }

  async function confirm() {
    if (!preview) return;
    setConfirmBusy(true);
    setError(null);
    try {
      const ds = await api.confirmTextDataset(preview.preview_id);
      const pick = await preselect(ds.dataset_id, question, numericCandidatesFallback(ds.profile.columns, ds.profile.dtypes));
      setCreated(ds);
      setNumeric(pick.numeric);
      setGroup(pick.group);
      setOutcome("");
      if (ds.profile.n < 5) {
        setWarning(
          `Only ${ds.profile.n} rows — the threshold grid needs at least 5. Add more rows to use the workbench.`
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the table.");
    } finally {
      setConfirmBusy(false);
    }
  }

  async function build() {
    if (!created || !canBuild) return;
    setBuildBusy(true);
    setBuildError(null);
    setWarning(null);
    try {
      const grid: CatalogueGrid = await catalogue.analyze({
        dataset_id: created.dataset_id,
        numeric,
        group: group || null,
        outcome: outcome || null,
      });
      saveSourceSnapshot({
        origin: "text",
        entry: null,
        question: question.trim() || null,
        why: null,
        dataset_id: created.dataset_id,
        session_id: created.session_id,
        dataset_hash: created.dataset_hash,
        source: "text",
        units: created.units,
        profile: created.profile as Parameters<typeof saveSourceSnapshot>[0]["profile"],
        sufficiency: null,
        analysis: grid,
        analysis_error: null,
        meta: {},
      });
      router.push("/source?ds=" + created.dataset_id);
    } catch (e) {
      setBuildError(e instanceof Error ? e.message : "Could not build the grid.");
      setBuildBusy(false);
    }
  }

  const steps: [string, string][] = [
    ["Paste a table", "any delimited numbers"],
    ["Confirm what Python read", "conversions shown, nothing guessed"],
    ["Pick the columns", "threshold · group · 0/1 outcome"],
    ["Move the cutoff", "the server already computed all 49"],
  ];
  const stage = created ? 2 : preview ? 1 : 0;

  return (
    <main className={styles.page}>
      <a className="bp-skip" href="#text-content">Skip to content</a>
      <header className={styles.topbar}>
        <Brand />
        <div className={styles.topActions}>
          <Link href="/">New question</Link>
          <Link href="/lab">
            Analysis lab <ArrowUpRight size={14} />
          </Link>
        </div>
      </header>
      <div className={styles.workspace} id="text-content" tabIndex={-1}>
        <div className={styles.head}>
          <h1>Bring your own data</h1>
          <p>
            Paste a table — prices by month, scores by opponent, usage by week.
            Python reads every number and shows you exactly what it converted,
            then hands you the same threshold workbench the catalogued sources
            get.
          </p>
        </div>

        <ol className={styles.steps} aria-label="Steps">
          {steps.map(([label, sub], i) => (
            <li
              key={label}
              style={{
                opacity: i <= stage ? 1 : 0.45,
                fontWeight: i === stage ? 650 : 500,
              }}
            >
              {i + 1}. {label} <small>{sub}</small>
            </li>
          ))}
        </ol>

        <section className={styles.step}>
          <h2 className={styles.stepLabel}>
            <b>1</b> Paste a table
          </h2>
          <TextQuestion value={question} change={setQuestion} disabled={confirmBusy || !!created} />
          <div className={styles.inputCard}>
            <textarea
              aria-label="Table text"
              placeholder={
                "e.g.\nplan, price, period\nBasic, 4.99, month\nPro, 9.99, month\nTeam, 24, month"
              }
              value={text}
              onChange={(e) => setText(e.target.value)}
              disabled={previewBusy}
            />
            <div className={styles.inputFoot}>
              <span className={styles.hint}>
                <code>comma</code>, <code>tab</code> or{" "}
                <code>semicolon</code> separated rows read instantly — no
                model call, no token spent.
              </span>
              <button
                className={styles.primary}
                disabled={previewBusy || text.trim().length < 8}
                onClick={() => void readTable()}
                type="button"
              >
                {previewBusy ? (
                  <LoaderCircle className={styles.spin} size={15} />
                ) : (
                  <ArrowRight size={15} />
                )}
                Read my table
              </button>
            </div>
          </div>
        </section>

        {preview && (
          <section className={styles.step}>
            <h2 className={styles.stepLabel}>
              <b>2</b> Confirm what Python read
            </h2>
            <TextPreviewCard
              index={1}
              preview={preview}
              confirming={confirmBusy}
              onConfirm={() => void confirm()}
              onEdit={() => {
                setPreview(null);
                setCreated(null);
                setError(null);
                setWarning(null);
              }}
            />
          </section>
        )}

        {created && (
          <section className={styles.step}>
            <h2 className={styles.stepLabel}>
              <b>3</b> Pick the columns
            </h2>
            <TextColumns key={created.dataset_id} numeric={numeric} group={group} className={styles.picker}>
              <div className={styles.field}>
                <label htmlFor="col-numeric">
                  Threshold column
                  <small>the number the cutoff moves across</small>
                </label>
                <select
                  id="col-numeric"
                  value={numeric}
                  onChange={(e) => setNumeric(e.target.value)}
                >
                  <option value="">— choose —</option>
                  {created.profile.columns.map((c) => (
                    <option key={c} value={c}>
                      {c}{" "}
                      {(created.profile.dtypes[c] ?? "").toLowerCase().startsWith("float")
                        ? "(numeric)"
                        : ""}
                    </option>
                  ))}
                </select>
              </div>
              <div className={styles.field}>
                <label htmlFor="col-group">
                  Group column <small>optional · compared side by side</small>
                </label>
                <select
                  id="col-group"
                  value={group}
                  onChange={(e) => setGroup(e.target.value)}
                >
                  <option value="">— none —</option>
                  {created.profile.columns
                    .filter((c) => c !== numeric)
                    .map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                </select>
              </div>
              <div className={styles.field}>
                <label htmlFor="col-outcome">
                  Outcome column <small>optional · values must be 0 or 1</small>
                </label>
                <select
                  id="col-outcome"
                  value={outcome}
                  onChange={(e) => setOutcome(e.target.value)}
                >
                  <option value="">— none · compare row shares —</option>
                  {created.profile.columns
                    .filter((c) => c !== numeric && c !== group)
                    .map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                </select>
              </div>
              <span className={styles.rowsNote}>
                <b>{created.profile.n.toLocaleString("en-US")}</b> rows ·{" "}
                {created.profile.columns.length} columns · grid span will be
                the 5th–95th percentile of <b>{numeric}</b>
              </span>
            </TextColumns>
            <div className={styles.inputFoot}>
              <span />
              <button
                className={styles.primary}
                disabled={!canBuild || buildBusy}
                onClick={() => void build()}
                type="button"
              >
                {buildBusy ? (
                  <LoaderCircle className={styles.spin} size={15} />
                ) : (
                  <ArrowRight size={15} />
                )}
                Build the threshold grid
              </button>
            </div>
          </section>
        )}

        <div
          className={
            error
              ? styles.status + " " + styles.err
              : warning
                ? styles.status + " " + styles.warn
                : buildError
                  ? styles.status + " " + styles.err
                  : styles.status
          }
          role="status"
        >
          {error ?? warning ?? buildError ??
            (preview && preview.status !== "unreadable"
              ? `Read ${preview.rows.length} rows. Check the conversions, then confirm the table.`
              : "")}
        </div>
      </div>
    </main>
  );
}

function numericCandidatesFallback(
  columns: string[],
  dtypes: Record<string, string>
): string {
  for (const c of columns) if (isNumericDtype(dtypes[c] ?? "")) return c;
  return "";
}