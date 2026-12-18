"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createParser } from "@openuidev/lang-core";
import { Renderer, type ActionEvent, type OpenUIError } from "@openuidev/react-lang";
import { Sparkles } from "lucide-react";
import { api, PlanRejectedError } from "@/lib/api";
import { routeFunctionRequest, type FunctionFamily } from "@/lib/functionExplorer";
import {
  MOCK_DATASET_LABEL,
  MOCK_INTEGRITY_SNAPSHOT,
  MOCK_SESSION_ID,
  MOCK_WELCH_RESULT,
} from "@/data/mockResult";
import { buildFixtureOpenUIProgram } from "@/lib/openui/fixtureProgram";
import {
  OpenUIHostProvider,
  statsOpenUILibrary,
  type OpenUIHostContextValue,
} from "@/lib/openui/library";
import { createBackendToolProvider } from "@/lib/openui/tools";
import type {
  CompareResponse,
  DatasetUploadResponse,
  Design,
  IntegritySnapshot,
  Result,
  Scalar,
} from "@/types/result";
import type {
  InterpretationState,
  MethodSpec,
  Plan,
  PlanConfirmation,
} from "@/types/plan";
import type { ManualRunPayload } from "./instruments/DesignConfirmCard";
import { TopBar } from "./system/TopBar";
import { SessionRail } from "./system/SessionRail";
import { IntegrityRail } from "./system/IntegrityRail";
import { ProvenanceDrawer } from "./system/ProvenanceDrawer";
import { CommandBar } from "./system/CommandBar";
import { COMPOSE_STAGES, ProgressLabel } from "./system/ProgressLabel";
import { DataPreviewCard } from "./instruments/DataPreviewCard";
import { DesignConfirmCard } from "./instruments/DesignConfirmCard";
import { InsightCard } from "./instruments/InsightCard";
import { CompareGroups } from "./instruments/CompareGroups";
import { ParamsPanel } from "./instruments/ParamsPanel";
import { RunCompareCard } from "./instruments/RunCompareCard";

type ComposeMode = "idle" | "streaming" | "openui" | "fixture" | "fallback";

const COMPOSE_TIMEOUT_MS = 15_000;
const INTERPRET_DEBOUNCE_MS = 400;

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

  // OpenUI generative composition state
  const [composeMode, setComposeMode] = useState<ComposeMode>(
    initialMock ? "fallback" : "idle"
  );
  const [compositionBase, setCompositionBase] = useState<Result | null>(null);
  const [openuiProgram, setOpenuiProgram] = useState<string | null>(null);
  const openuiStreaming = composeMode === "streaming";
  const [composeReason, setComposeReason] = useState<string | null>(
    initialMock ? "mock mode active" : null
  );

  // Planner (POST /plan) and registry (GET /methods)
  const [methods, setMethods] = useState<MethodSpec[] | null>(null);
  const [methodsError, setMethodsError] = useState<string | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planning, setPlanning] = useState(false);
  const [planningQuestion, setPlanningQuestion] = useState<string | null>(null);
  const [planRejection, setPlanRejection] = useState<string[] | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planKey, setPlanKey] = useState(0);

  // POST /runs/{id}/interpret results, by run id
  const [interpretations, setInterpretations] = useState<
    Record<string, InterpretationState>
  >({});
  const interpretRequested = useRef<Set<string>>(new Set());

  // Function explorer (no dataset needed)
  const [explorer, setExplorer] = useState<{
    family: FunctionFamily;
    degree: number;
    key: number;
  } | null>(null);
  const mainRef = useRef<HTMLElement | null>(null);

  const [isUploading, setIsUploading] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [isRerunning, setIsRerunning] = useState(false);
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const commandInputRef = useRef<HTMLInputElement | null>(null);
  const composeAbortRef = useRef<AbortController | null>(null);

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

  useEffect(() => {
    return () => {
      composeAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (isMock || methods) return;
    let cancelled = false;
    api
      .getMethods()
      .then((items) => {
        if (!cancelled) {
          setMethods(items);
          setMethodsError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setMethodsError(err instanceof Error ? err.message : "GET /methods failed");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [isMock, methods]);

  const requestInterpretation = useCallback((runId: string) => {
    if (interpretRequested.current.has(runId)) return;
    interpretRequested.current.add(runId);
    setInterpretations((prev) => ({ ...prev, [runId]: { status: "loading" } }));
    api
      .interpretRun(runId)
      .then((data) => {
        setInterpretations((prev) => ({
          ...prev,
          [runId]: { status: "ready", data },
        }));
      })
      .catch(() => {
        // Never invent text: show the run's own numbers and say so.
        setInterpretations((prev) => ({
          ...prev,
          [runId]: { status: "unavailable" },
        }));
      });
  }, []);

  const activeRun = useMemo(() => {
    if (!activeRunId) return runs[0] ?? null;
    return runs.find((r) => r.id === activeRunId) ?? runs[0] ?? null;
  }, [runs, activeRunId]);

  // Interpret each run and rerun once it is active. Slider drags create many
  // children, so wait until the active run settles.
  const activeRunIdForInterpret = activeRun?.id ?? null;
  useEffect(() => {
    if (isMock || !activeRunIdForInterpret) return;
    const id = activeRunIdForInterpret;
    const timer = setTimeout(() => requestInterpretation(id), INTERPRET_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [activeRunIdForInterpret, isMock, requestInterpretation]);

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

  // Fetch comparison in fallback mode when activeRun & compareRunId differ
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

  const composeWithOpenUI = useCallback(async (run: Result) => {
    composeAbortRef.current?.abort();
    const controller = new AbortController();
    composeAbortRef.current = controller;

    const timeoutId = setTimeout(() => {
      controller.abort("timeout");
    }, COMPOSE_TIMEOUT_MS);

    setCompositionBase(run);
    setComposeMode("streaming");
    setOpenuiProgram("");
    setComposeReason("composing layout with OpenUI…");

    const payload = {
      run_id: run.id,
      session_id: run.session_id,
      method: run.method,
      question: run.question,
      status: run.status,
      design: {
        sampling: run.design.sampling,
        confirmed: run.design.confirmed,
        variables: run.design.variables,
        group_labels: run.design.groups?.map((g) => g.label),
      },
      editable_params: Object.entries(run.params)
        .filter(([, p]) => p.editable)
        .map(([key, p]) => ({
          key,
          type: p.type,
          min: p.min ?? null,
          max: p.max ?? null,
          step: p.step ?? null,
        })),
      assumptions: run.assumptions.map((a) => ({
        check: a.check,
        passed: a.passed,
      })),
    };

    try {
      const response = await fetch("/api/compose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });

      if (composeAbortRef.current !== controller) return;
      if (!response.ok || !response.body) {
        let reason = `HTTP ${response.status}`;
        try {
          const errJson = (await response.json()) as {
            error?: string;
            code?: string;
          };
          if (errJson.code === "MISSING_API_KEY") {
            reason = "no API key set";
          } else if (errJson.error) {
            reason = errJson.error;
          }
        } catch {
          // ignore
        }
        setComposeMode("fallback");
        setOpenuiProgram(null);
        setComposeReason(reason);
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let accumulated = "";

      while (true) {
        const { value, done } = await reader.read();
        if (composeAbortRef.current !== controller) return;
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        if (chunk) {
          accumulated += chunk;
        }
      }

      if (!accumulated.trim()) {
        setComposeMode("fallback");
        setOpenuiProgram(null);
        setComposeReason("empty stream from provider");
      } else {
        // Never execute partial Query declarations from a broken stream.
        const parsed = createParser(
          statsOpenUILibrary.toJSONSchema(), "Stack"
        ).parse(accumulated);
        if (parsed.root?.typeName !== "Stack" || parsed.meta.incomplete ||
            !Array.isArray(parsed.root.props.children) || !parsed.root.props.children.length ||
            parsed.meta.unresolved.length || !parsed.queryStatements.length ||
            parsed.mutationStatements.length) {
          throw new Error("Invalid OpenUI layout");
        }
        setOpenuiProgram(accumulated);
        setComposeMode("openui");
        setComposeReason("composed by OpenUI");
      }
    } catch (err: unknown) {
      if (composeAbortRef.current !== controller) return;
      if (controller.signal.aborted && controller.signal.reason === "timeout") {
        setComposeMode("fallback");
        setOpenuiProgram(null);
        setComposeReason("composition timed out (15s)");
        return;
      }
      if (controller.signal.aborted) {
        return;
      }
      const msg = err instanceof Error ? err.message : "composition failed";
      setComposeMode("fallback");
      setOpenuiProgram(null);
      setComposeReason(msg);
    } finally {
      clearTimeout(timeoutId);
    }
  }, []);

  const handleLoadFixtureProgram = useCallback(() => {
    if (!activeRun) return;
    composeAbortRef.current?.abort();
    setCompositionBase(activeRun);
    composeAbortRef.current = null;
    const program = buildFixtureOpenUIProgram(activeRun);
    setOpenuiProgram(program);
    setComposeMode("fixture");
    setComposeReason("fixture OpenUI Lang active (no LLM key)");
  }, [activeRun]);

  const handleToggleMockMode = useCallback(() => {
    composeAbortRef.current?.abort();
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
      setPlan(null);
      setPlanRejection(null);
      setPlanError(null);
      setComposeMode("idle");
      setOpenuiProgram(null);
      setComposeReason(null);
      setNotice(
        "Switched to Live FastAPI backend (http://localhost:8000). Upload a CSV to start."
      );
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
      setComposeMode("fallback");
      setOpenuiProgram(null);
      setComposeReason("mock mode active");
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
        setPlan(null);
        setPlanRejection(null);
        setPlanError(null);
        setPlanKey((k) => k + 1);
        const freshIntegrity = await api.getSessionIntegrity(
          uploaded.session_id,
          false
        );
        setIntegrity(freshIntegrity);
        setNotice(
          `Dataset "${file.name}" profiled (${uploaded.profile.n} rows, ${uploaded.profile.columns.length} columns). Ask a question below to plan an analysis.`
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
    async (payload: ManualRunPayload) => {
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
        // Summary and layout start together, right after the run.
        if (!isMock) requestInterpretation(created.id);
        void composeWithOpenUI(created);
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
    [composeWithOpenUI, isMock, requestInterpretation]
  );

  const handleAskQuestion = useCallback(
    async (question: string) => {
      if (!dataset || !sessionId) return;
      setPlanning(true);
      setPlanningQuestion(question);
      setPlan(null);
      setPlanRejection(null);
      setPlanError(null);
      setPlanKey((k) => k + 1);
      setNotice(null);
      mainRef.current?.scrollTo({ top: 0, behavior: "smooth" });
      try {
        const next = await api.createPlan({
          session_id: sessionId,
          dataset_id: dataset.dataset_id,
          question,
        });
        setPlan(next);
        setNotice("Plan ready. Check the proposed design, then Confirm & run.");
      } catch (err: unknown) {
        if (err instanceof PlanRejectedError) {
          setPlanRejection(err.reasons);
          setNotice("The planner found no valid method. Pick one manually.");
        } else {
          const msg = err instanceof Error ? err.message : "Planner failed";
          setPlanError(msg);
          setNotice(`Planner error: ${msg}`);
        }
      } finally {
        setPlanKey((k) => k + 1);
        setPlanning(false);
      }
    },
    [dataset, sessionId]
  );

  const handleConfirmPlan = useCallback(
    async (planId: string, body: PlanConfirmation) => {
      setIsRunning(true);
      setNotice(null);
      try {
        const created = await api.confirmPlan(planId, body);
        setConfirmedDesign({
          method: created.method,
          question: created.question,
          design: created.design,
        });
        setRuns((prev) => [...prev, created]);
        setActiveRunId(created.id);
        setCompareRunId(null);
        setPinnedRunId(null);
        // Summary and layout start together, right after the run.
        requestInterpretation(created.id);
        void composeWithOpenUI(created);
        const nextIntegrity = await api.getSessionIntegrity(
          created.session_id,
          false
        );
        setIntegrity(nextIntegrity);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Confirm failed";
        setNotice(`Run error: ${msg}`);
        // Re-open the proposal so the user can adjust and retry.
        setPlanKey((k) => k + 1);
      } finally {
        setIsRunning(false);
      }
    },
    [composeWithOpenUI, requestInterpretation]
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
        if (!isMock) requestInterpretation(child.id);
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
    [activeRun, isMock, pinnedRunId, requestInterpretation]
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
      if (!text) return;
      // Keyword routing to a whitelisted family. Text is never evaluated.
      const fn = routeFunctionRequest(text);
      if (fn) {
        setExplorer((prev) => ({ ...fn, key: (prev?.key ?? 0) + 1 }));
        setNotice(`Opened the ${fn.family} function explorer.`);
        mainRef.current?.scrollTo({ top: 0, behavior: "smooth" });
        return;
      }
      if (!isMock && dataset) {
        void handleAskQuestion(text);
        return;
      }
      if (isMock && activeRun) {
        void composeWithOpenUI({ ...activeRun, question: text });
        return;
      }
      setNotice(
        `Upload a CSV first to ask "${text}", or try "explore a sigmoid function".`
      );
    },
    [activeRun, composeWithOpenUI, dataset, handleAskQuestion, handleUploadFile, isMock]
  );

  const toolProvider = useMemo(
    () =>
      createBackendToolProvider({
        useMock: isMock,
        base: compositionBase,
        onRunFetched: (res) => {
          setRuns((prev) =>
            prev.some((r) => r.id === res.id) ? prev : [...prev, res]
          );
        },
        onRerunCreated: (child) => {
          setRuns((prev) =>
            prev.some((r) => r.id === child.id) ? prev : [...prev, child]
          );
        },
        onIntegrityFetched: (nextInteg) => {
          setIntegrity(nextInteg);
        },
      }),
    [isMock, compositionBase]
  );

  const hostBridgeValue = useMemo<OpenUIHostContextValue>(
    () => ({
      source: toolProvider,
      onActiveRun: setActiveRunId,
      isMock,
      integrity,
      dataset,
      datasetFilename,
      sampleRows,
      confirmedDesign,
      pinnedRunId,
      compareRunId,
      onUploadFile: handleUploadFile,
      onConfirmAndRun: handleConfirmAndRun,
      methods,
      plan,
      planning,
      planRejection,
      onConfirmPlan: handleConfirmPlan,
      interpretation: (runId: string) => interpretations[runId] ?? null,
      onCloseExplorer: () => setExplorer(null),
      onHostRerun: (params) => {
        setComposeMode("fallback");
        setComposeReason("control has no reactive binding");
        void handleRerun(params);
      },
      onPinCompare: handlePinCompare,
      onCloseCompare: () => {
        setCompareRunId(null);
        setPinnedRunId(null);
      },
    }),
    [
      toolProvider,
      isMock,
      integrity,
      dataset,
      datasetFilename,
      sampleRows,
      confirmedDesign,
      pinnedRunId,
      compareRunId,
      handleUploadFile,
      handleConfirmAndRun,
      methods,
      plan,
      planning,
      planRejection,
      handleConfirmPlan,
      interpretations,
      handleRerun,
      handlePinCompare,
    ]
  );

  const handleOpenUIAction = useCallback((event: ActionEvent) => {
    if (event.type === "continue_conversation") {
      setNotice(`OpenUI action: ${event.humanFriendlyMessage}`);
    }
  }, []);

  const handleOpenUIError = useCallback(
    (errors: OpenUIError[]) => {
      if (openuiStreaming || errors.length === 0) return;
      const fatal = errors.filter((e) => e.severity !== "warning");
      if (fatal.length > 0) {
        setComposeMode("fallback");
        setOpenuiProgram(null);
        setComposeReason(`OpenUI error: ${fatal[0].message}`);
      }
    },
    [openuiStreaming]
  );

  const headerLabel = isMock
    ? MOCK_DATASET_LABEL
    : datasetFilename ??
      (sessionId ? `session:${sessionId.slice(0, 8)}` : "no dataset");

  const isOpenUIRendering =
    (composeMode === "openui" || composeMode === "fixture") &&
    openuiProgram !== null;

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
          onSelectRun={(id) => {
            setActiveRunId(id);
            if (isOpenUIRendering) {
              setComposeMode("fallback");
              setComposeReason("inspecting selected run");
            }
          }}
          onToggleCompare={handleToggleCompare}
        />

        {/* Centre Canvas — OpenUI generative Renderer or deterministic fallback layout */}
        <main
          ref={mainRef}
          className="instrument-canvas flex-1 overflow-y-auto p-4"
        >
          <div className="mx-auto grid max-w-[1280px] grid-cols-12 gap-3">
            {/* Function explorer, placed through the OpenUI library */}
            {explorer && (
              <div className="col-span-12">
                <OpenUIHostProvider value={hostBridgeValue}>
                  <Renderer
                    key={explorer.key}
                    library={statsOpenUILibrary}
                    response={`root = Stack([fx])\nfx = FunctionExplorer(${JSON.stringify(
                      explorer.family
                    )}, ${explorer.degree}, 12)`}
                    isStreaming={false}
                    toolProvider={toolProvider.tools}
                  />
                </OpenUIHostProvider>
              </div>
            )}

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
                  key={`${dataset.dataset_id}:${planKey}`}
                  datasetId={dataset.dataset_id}
                  profile={dataset.profile}
                  methods={methods}
                  methodsError={methodsError}
                  plan={plan}
                  planning={planning}
                  planningQuestion={planningQuestion}
                  planRejection={planRejection}
                  planError={planError}
                  confirmedDesign={confirmedDesign}
                  running={isRunning}
                  onConfirmPlan={handleConfirmPlan}
                  onConfirmAndRun={handleConfirmAndRun}
                />
              </div>
            )}

            {/* Composition status strip when an active Run exists */}
            {activeRun && (
              <div className="col-span-12 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-bg-1/80 px-3 py-1.5 font-mono text-[11px]">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-3.5 w-3.5 text-accent" />
                  {(composeMode === "openui" || openuiStreaming) && (
                    <span className="rounded border border-accent/45 bg-accent/10 px-1.5 py-0.5 text-[10px] text-accent">
                      {openuiStreaming ? "openui streaming…" : "openui composed"}
                    </span>
                  )}
                  {composeMode === "fixture" && (
                    <span className="rounded border border-run-a/45 bg-run-a/10 px-1.5 py-0.5 text-[10px] text-run-a">
                      openui fixture
                    </span>
                  )}
                  {(composeMode === "fallback" || composeMode === "idle") && (
                    <span className="rounded border border-line bg-bg-2 px-1.5 py-0.5 text-[10px] text-text-mid">
                      fallback layout
                    </span>
                  )}
                  {openuiStreaming ? (
                    <ProgressLabel
                      key={compositionBase?.id ?? "compose"}
                      stages={COMPOSE_STAGES}
                      className="text-[11px] text-text-mid"
                    />
                  ) : (
                    composeReason && (
                      <span className="text-text-lo">{composeReason}</span>
                    )
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleLoadFixtureProgram}
                    className="rounded border border-line bg-bg-2 px-2 py-0.5 text-[10px] text-text-mid transition-colors hover:border-run-a/60 hover:text-run-a"
                    title="Render the deterministic OpenUI Lang fixture through <Renderer /> with live toolProvider"
                  >
                    test OpenUI fixture
                  </button>
                  <button
                    type="button"
                    onClick={() => void composeWithOpenUI(activeRun)}
                    className="rounded border border-accent/45 bg-accent/10 px-2 py-0.5 text-[10px] text-accent transition-colors hover:bg-accent hover:text-bg-0"
                  >
                    compose layout
                  </button>
                  {isOpenUIRendering && (
                    <button
                      type="button"
                      onClick={() => {
                        composeAbortRef.current?.abort();
                        setComposeMode("fallback");
                        setOpenuiProgram(null);
                        setComposeReason("manual fallback");
                      }}
                      className="rounded border border-line bg-bg-2 px-2 py-0.5 text-[10px] text-text-mid hover:text-text-hi"
                    >
                      use fallback
                    </button>
                  )}
                </div>
              </div>
            )}

            {/* OpenUI Generative Canvas */}
            {activeRun && isOpenUIRendering && (
              <div className="col-span-12">
                <OpenUIHostProvider value={hostBridgeValue}>
                  <Renderer
                    library={statsOpenUILibrary}
                    response={openuiProgram}
                    isStreaming={openuiStreaming}
                    toolProvider={toolProvider.tools}
                    onAction={handleOpenUIAction}
                    onError={handleOpenUIError}
                  />
                </OpenUIHostProvider>
              </div>
            )}

            {/* Fixed Default Fallback Layout */}
            {activeRun && !isOpenUIRendering && (
              <>
                <div className="col-span-12">
                  <InsightCard
                    result={activeRun}
                    ghostResult={ghostRun}
                    integrityEntry={activeIntegrityEntry}
                    interpretation={
                      activeRun ? interpretations[activeRun.id] ?? null : null
                    }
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
              </>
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
        pending={isUploading || isRunning || planning}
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
