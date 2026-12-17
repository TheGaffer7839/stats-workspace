"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  MOCK_DATASET_LABEL,
  MOCK_INTEGRITY_SNAPSHOT,
  MOCK_SESSION_ID,
  MOCK_WELCH_RESULT,
} from "@/data/mockResult";
import type {
  CompareResponse,
  DatasetUploadResponse,
  Design,
  IntegritySnapshot,
  Result,
  Scalar,
} from "@/types/result";
import { TopBar } from "./system/TopBar";
import { SessionRail } from "./system/SessionRail";
import { IntegrityRail } from "./system/IntegrityRail";
import { ProvenanceDrawer } from "./system/ProvenanceDrawer";
import { CommandBar } from "./system/CommandBar";
import { DataPreviewCard } from "./instruments/DataPreviewCard";
import { DesignConfirmCard } from "./instruments/DesignConfirmCard";
import { InsightCard } from "./instruments/InsightCard";
import { CompareGroups } from "./instruments/CompareGroups";
import { ParamsPanel } from "./instruments/ParamsPanel";
import { RunCompareCard } from "./instruments/RunCompareCard";

function emptyIntegrity(familyId = "pending"): IntegritySnapshot {
  return {
    family_id: familyId,
    correction_revision: 0,
    family_n: 0,
    session_test_count: 0,
    tests: [],
    warnings: [],
  };
}

async function parseCsvSample(
  file: File
): Promise<{ headers: string[]; rows: string[][] } | null> {
  try {
    const text = await file.slice(0, 32 * 1024).text();
    const lines = text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length === 0) return null;
    const splitLine = (line: string) =>
      line.split(",").map((cell) => cell.replace(/^"|"$/g, "").trim());
    const headers = splitLine(lines[0]);
    const rows = lines.slice(1, 9).map(splitLine);
    return { headers, rows };
  } catch {
    return null;
  }
}

export function Workspace() {
  const initialMock = api.isMockDefault();

  const [isMock, setIsMock] = useState<boolean>(initialMock);
  const [sessionId, setSessionId] = useState<string | null>(
    initialMock ? MOCK_SESSION_ID : null
  );
  const [dataset, setDataset] = useState<DatasetUploadResponse | null>(null);
  const [datasetFilename, setDatasetFilename] = useState<string | null>(null);
  const [sampleRows, setSampleRows] = useState<{
    headers: string[];
    rows: string[][];
  } | null>(null);
  const [confirmedDesign, setConfirmedDesign] = useState<{
    method: string;
    question: string;
    design: Design;
  } | null>(null);

  const [runs, setRuns] = useState<Result[]>(
    initialMock ? [MOCK_WELCH_RESULT] : []
  );
  const [activeRunId, setActiveRunId] = useState<string | null>(
    initialMock ? MOCK_WELCH_RESULT.id : null
  );
  const [pinnedRunId, setPinnedRunId] = useState<string | null>(null);
  const [compareRunId, setCompareRunId] = useState<string | null>(null);
  const [comparison, setComparison] = useState<CompareResponse | null>(null);
  const [integrity, setIntegrity] = useState<IntegritySnapshot>(
    initialMock ? MOCK_INTEGRITY_SNAPSHOT : emptyIntegrity()
  );

  const [isUploading, setIsUploading] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [isRerunning, setIsRerunning] = useState(false);
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const commandInputRef = useRef<HTMLInputElement | null>(null);

  // Global Cmd+K / Ctrl+K shortcut to focus CommandBar
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        commandInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const activeRun = useMemo(() => {
    if (!activeRunId) return runs[0] ?? null;
    return runs.find((r) => r.id === activeRunId) ?? runs[0] ?? null;
  }, [runs, activeRunId]);

  const ghostRun = useMemo(() => {
    if (!activeRun?.parent_id) return null;
    return runs.find((r) => r.id === activeRun.parent_id) ?? null;
  }, [activeRun, runs]);

  const activeIntegrityEntry = useMemo(() => {
    if (!activeRun?.test) return null;
    return (
      integrity.tests.find(
        (t) => t.hypothesis_id === activeRun.test?.hypothesis_id
      ) ?? null
    );
  }, [activeRun, integrity.tests]);

  // Fetch comparison whenever activeRun & compareRunId differ
  useEffect(() => {
    if (!activeRun || !compareRunId || compareRunId === activeRun.id) {
      return;
    }
    let cancelled = false;
    api
      .compareRuns(compareRunId, activeRun.id, isMock)
      .then((res) => {
        if (!cancelled) setComparison(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setComparison(null);
          const msg = err instanceof Error ? err.message : "Compare failed";
          setNotice(`Compare error: ${msg}`);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeRun, compareRunId, isMock]);

  const activeComparison =
    activeRun &&
    compareRunId &&
    compareRunId !== activeRun.id &&
    comparison &&
    comparison.a.id === compareRunId &&
    comparison.b.id === activeRun.id
      ? comparison
      : null;

  const handleToggleMockMode = useCallback(() => {
    if (isMock) {
      setIsMock(false);
      setSessionId(null);
      setDataset(null);
      setDatasetFilename(null);
      setSampleRows(null);
      setConfirmedDesign(null);
      setRuns([]);
      setActiveRunId(null);
      setPinnedRunId(null);
      setCompareRunId(null);
      setComparison(null);
      setIntegrity(emptyIntegrity());
      setNotice("Switched to Live FastAPI backend (http://localhost:8000). Upload a CSV to start.");
    } else {
      const snap = api.getMockWorkspace();
      setIsMock(true);
      setSessionId(snap.sessionId);
      setDataset(null);
      setDatasetFilename(MOCK_DATASET_LABEL);
      setSampleRows(null);
      setConfirmedDesign(null);
      setRuns(snap.runs);
      setActiveRunId(snap.runs[0]?.id ?? null);
      setPinnedRunId(null);
      setCompareRunId(null);
      setComparison(null);
      setIntegrity(snap.integrity);
      setNotice("Switched to local mock Welch t-test fixture.");
    }
  }, [isMock]);

  const handleUploadFile = useCallback(
    async (file: File) => {
      if (isMock) {
        setNotice(
          "Currently in Mock mode. Click the MOCK DATA pill in the top bar to switch to Live API and upload CSVs."
        );
        return;
      }

      setIsUploading(true);
      setNotice(null);
      try {
        const [uploaded, preview] = await Promise.all([
          api.uploadDataset(file, sessionId ?? undefined, false),
          parseCsvSample(file),
        ]);
        setDataset(uploaded);
        setSessionId(uploaded.session_id);
        setDatasetFilename(file.name);
        setSampleRows(preview);
        setConfirmedDesign(null);
        const freshIntegrity = await api.getSessionIntegrity(
          uploaded.session_id,
          false
        );
        setIntegrity(freshIntegrity);
        setNotice(
          `Dataset "${file.name}" profiled (${uploaded.profile.n} rows, ${uploaded.profile.columns.length} columns). Confirm design below to run.`
        );
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "CSV upload failed";
        setNotice(`Upload failed: ${msg}`);
      } finally {
        setIsUploading(false);
      }
    },
    [isMock, sessionId]
  );

  const handleConfirmAndRun = useCallback(
    async (payload: {
      dataset_id: string;
      method: string;
      question: string;
      design: Design;
    }) => {
      setIsRunning(true);
      setNotice(null);
      try {
        const created = await api.createRun(payload, isMock);
        setConfirmedDesign({
          method: payload.method,
          question: payload.question,
          design: payload.design,
        });
        setRuns((prev) => [...prev, created]);
        setActiveRunId(created.id);
        const nextIntegrity = await api.getSessionIntegrity(
          created.session_id,
          isMock
        );
        setIntegrity(nextIntegrity);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Run failed";
        setNotice(`Run error: ${msg}`);
      } finally {
        setIsRunning(false);
      }
    },
    [isMock]
  );

  const handleRerun = useCallback(
    async (changedParams: Record<string, Scalar>) => {
      if (!activeRun) return;
      setIsRerunning(true);
      setNotice(null);
      try {
        const child = await api.rerunWithParams(
          activeRun.id,
          changedParams,
          isMock
        );
        setRuns((prev) => [...prev, child]);
        setActiveRunId(child.id);
        setCompareRunId(pinnedRunId ?? activeRun.id);
        const nextIntegrity = await api.getSessionIntegrity(
          child.session_id,
          isMock
        );
        setIntegrity(nextIntegrity);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Rerun failed";
        setNotice(`Rerun error: ${msg}`);
      } finally {
        setIsRerunning(false);
      }
    },
    [activeRun, isMock, pinnedRunId]
  );

  const handlePinCompare = useCallback(() => {
    if (!activeRun) return;
    if (pinnedRunId === activeRun.id && compareRunId) {
      setPinnedRunId(null);
      setCompareRunId(null);
      setNotice(null);
      return;
    }

    if (runs.length >= 2) {
      const targetId =
        activeRun.parent_id ??
        runs.find((r) => r.id !== activeRun.id)?.id ??
        null;
      setPinnedRunId(activeRun.id);
      if (targetId) {
        setCompareRunId(targetId);
        setNotice(
          `Comparing ${targetId.slice(0, 8)} (A) against ${activeRun.id.slice(
            0,
            8
          )} (B).`
        );
      }
      return;
    }

    setPinnedRunId(activeRun.id);
    setNotice(
      `Pinned ${activeRun.id.slice(
        0,
        8
      )} as baseline A. Adjust a parameter in controls to create child B and compare.`
    );
  }, [activeRun, compareRunId, pinnedRunId, runs]);

  const handleToggleCompare = useCallback(
    (otherRunId: string) => {
      if (!activeRun || otherRunId === activeRun.id) return;
      setCompareRunId((prev) => (prev === otherRunId ? null : otherRunId));
    },
    [activeRun]
  );

  const handleExportJson = useCallback(() => {
    if (!activeRun) return;
    const blob = new Blob([JSON.stringify(activeRun, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${activeRun.id.slice(0, 8)}-${activeRun.method}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }, [activeRun]);

  const handleCommandSubmit = useCallback(
    (text: string, file?: File) => {
      if (file) {
        handleUploadFile(file);
        return;
      }
      if (text) {
        setNotice(
          `Prompt "${text}" noted. AI planner / OpenUI composition connects in the next phase; use data.preview + design.confirm above to run.`
        );
      }
    },
    [handleUploadFile]
  );

  const headerLabel = isMock
    ? MOCK_DATASET_LABEL
    : datasetFilename ??
      (sessionId ? `session:${sessionId.slice(0, 8)}` : "no dataset");

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-bg-0 text-text-hi">
      <TopBar
        datasetLabel={headerLabel}
        runCount={runs.length}
        testCount={integrity.session_test_count}
        isMock={isMock}
        hasActiveRun={activeRun !== null}
        onToggleMockMode={handleToggleMockMode}
        onOpenProvenance={() => setProvenanceOpen(true)}
        onExportJson={handleExportJson}
        onFocusCommandBar={() => commandInputRef.current?.focus()}
      />

      <div className="flex min-h-0 flex-1 overflow-hidden">
        <SessionRail
          runs={runs}
          activeRunId={activeRun?.id ?? null}
          compareRunId={compareRunId}
          onSelectRun={(id) => setActiveRunId(id)}
          onToggleCompare={handleToggleCompare}
        />

        {/* Centre Canvas — 12-column grid over dot-grid background */}
        <main className="instrument-canvas flex-1 overflow-y-auto p-4">
          <div className="mx-auto grid max-w-[1280px] grid-cols-12 gap-3">
            {/* Live mode: CSV upload / data.preview & design.confirm */}
            {!isMock && (
              <div className="col-span-12">
                <DataPreviewCard
                  dataset={dataset}
                  filename={datasetFilename}
                  sampleRows={sampleRows}
                  uploading={isUploading}
                  onUploadFile={handleUploadFile}
                  index={0}
                />
              </div>
            )}

            {!isMock && dataset && (
              <div className="col-span-12">
                <DesignConfirmCard
                  key={dataset.dataset_id}
                  datasetId={dataset.dataset_id}
                  profile={dataset.profile}
                  confirmedDesign={confirmedDesign}
                  running={isRunning}
                  onConfirmAndRun={handleConfirmAndRun}
                />
              </div>
            )}

            {/* Active Result Instruments */}
            {activeRun && (
              <>
                <div className="col-span-12">
                  <InsightCard
                    result={activeRun}
                    ghostResult={ghostRun}
                    integrityEntry={activeIntegrityEntry}
                    isMock={isMock}
                    index={0}
                  />
                </div>

                <div className="col-span-12 xl:col-span-8">
                  <CompareGroups
                    result={activeRun}
                    ghostResult={ghostRun}
                    isMock={isMock}
                    index={1}
                  />
                </div>

                <div className="col-span-12 xl:col-span-4 flex">
                  <ParamsPanel
                    key={activeRun.id}
                    result={activeRun}
                    isMock={isMock}
                    isRerunning={isRerunning}
                    isPinnedCompare={
                      pinnedRunId === activeRun.id || compareRunId !== null
                    }
                    index={2}
                    onRerun={handleRerun}
                    onPinCompare={handlePinCompare}
                  />
                </div>
              </>
            )}

            {/* Side-by-side diff card from GET /compare?a=&b= */}
            {activeComparison && (
              <div className="col-span-12">
                <RunCompareCard
                  comparison={activeComparison}
                  isMock={isMock}
                  onClose={() => {
                    setCompareRunId(null);
                    setPinnedRunId(null);
                  }}
                />
              </div>
            )}
          </div>
        </main>

        <IntegrityRail
          result={activeRun}
          runs={runs}
          integrity={integrity}
          isMock={isMock}
          onOpenProvenance={() => setProvenanceOpen(true)}
          onSelectAlternative={(method) =>
            setNotice(
              `Alternative method "${method}" selected — choose it in design.confirm above to run.`
            )
          }
        />
      </div>

      <CommandBar
        inputRef={commandInputRef}
        pending={isUploading || isRunning}
        isMock={isMock}
        statusNotice={notice}
        onSubmit={handleCommandSubmit}
        onUploadFile={handleUploadFile}
      />

      {activeRun && (
        <ProvenanceDrawer
          open={provenanceOpen}
          result={activeRun}
          isMock={isMock}
          onClose={() => setProvenanceOpen(false)}
        />
      )}
    </div>
  );
}
