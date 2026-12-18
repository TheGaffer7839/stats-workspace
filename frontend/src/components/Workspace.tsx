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
  MOCK_SIM_DATASET,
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
  Preprocessing,
  PreprocessingSupport,
  Result,
  Scalar,
  SweepResponse,
  TextPreview,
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
import { TextPreviewCard } from "./instruments/TextPreviewCard";
import { looksLikeData, previewSample, previewToCsv } from "@/lib/textData";
import { DesignConfirmCard } from "./instruments/DesignConfirmCard";
import { InsightCard } from "./instruments/InsightCard";
import { CompareGroups } from "./instruments/CompareGroups";
import { ParamsPanel } from "./instruments/ParamsPanel";
import { RunCompareCard } from "./instruments/RunCompareCard";
import { SweepCard, type SweepParamOption } from "./instruments/SweepCard";
import {
  emptyPreprocessing,
  isPreprocessingActive,
  methodSupportsPreprocessing,
  OUTLIER_BOUNDS,
  PreprocessingRejectedError,
} from "@/lib/preprocessing";
import {
  isSimulatedRun,
  mergeSimIntegrity,
  parseSimCsv,
  planPreprocessing,
  rolesFromResult,
  SIM_METHODS,
  SimValidationError,
  type SimDataset,
} from "@/lib/sim";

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
  // Plain-text data entry: a preview waits for Confirm before it is a dataset.
  const [textPreview, setTextPreview] = useState<TextPreview | null>(null);
  const [textBusy, setTextBusy] = useState(false);
  const [commandDraft, setCommandDraft] = useState({ text: "", key: 0 });
  const [isRunning, setIsRunning] = useState(false);
  const [isRerunning, setIsRerunning] = useState(false);
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  // Preprocessing experiment state — host-driven, never LLM-reactive. The
  // uploaded CSV is parsed client-side so the simulator can run without the
  // backend preprocessing contract.
  const [simDataset, setSimDataset] = useState<SimDataset | null>(null);
  const [preprocessing, setPreprocessing] =
    useState<Preprocessing>(() => emptyPreprocessing());
  const [preprocessingErrors, setPreprocessingErrors] = useState<
    Record<string, string>
  >({});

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

  // --- Preprocessing / simulator wiring -------------------------------------

  const activeMethodSpec = useMemo(
    () =>
      activeRun && methods
        ? methods.find((m) => m.id === activeRun.method) ?? null
        : null,
    [activeRun, methods]
  );

  /** Support reported by GET /methods; null while the contract is absent. */
  const backendPreprocessingSupport = useMemo(
    () => methodSupportsPreprocessing(activeMethodSpec),
    [activeMethodSpec]
  );
  const preprocessingLive = backendPreprocessingSupport !== null;

  /** Backend support when reported, else full support for simulator methods. */
  const supportForMethod = useCallback(
    (method: string): PreprocessingSupport | null => {
      const spec = methods?.find((m) => m.id === method) ?? null;
      const reported = methodSupportsPreprocessing(spec);
      if (reported) return reported;
      if (SIM_METHODS.has(method)) {
        return {
          filters: true,
          outliers: true,
          transforms: true,
          resampling: true,
        };
      }
      return null;
    },
    [methods]
  );

  const activePreprocessingSupport = useMemo(
    () => (activeRun ? supportForMethod(activeRun.method) : null),
    [activeRun, supportForMethod]
  );

  /** Dataset the simulator runs over: uploaded CSV, else the mock fixture. */
  const simDatasetForRun = useMemo(
    () => simDataset ?? MOCK_SIM_DATASET,
    [simDataset]
  );

  /** Live row accounting + field-level validation for the current draft. */
  const prepPlan = useMemo(() => {
    if (!activeRun) {
      return { steps: null, error: null as SimValidationError | null };
    }
    try {
      const plan = planPreprocessing(
        simDatasetForRun,
        preprocessing,
        rolesFromResult(activeRun)
      );
      return { steps: plan.steps, error: null as SimValidationError | null };
    } catch (err) {
      if (err instanceof SimValidationError) {
        return { steps: null, error: err };
      }
      return { steps: null, error: null as SimValidationError | null };
    }
  }, [activeRun, simDatasetForRun, preprocessing]);

  const panelPreprocessingErrors = useMemo(() => {
    if (prepPlan.error && Object.keys(prepPlan.error.fields).length > 0) {
      return prepPlan.error.fields;
    }
    return preprocessingErrors;
  }, [prepPlan, preprocessingErrors]);

  const prepStepsLive =
    prepPlan.steps != null &&
    prepPlan.steps.length > 0 &&
    isPreprocessingActive(preprocessing);

  const datasetColumns = useMemo(() => {
    if (simDataset) return simDataset.columns;
    if (dataset) return dataset.profile.columns;
    return null;
  }, [simDataset, dataset]);

  const numericDatasetColumns = useMemo(() => {
    if (simDataset) {
      return simDataset.columns.filter((c) => simDataset.numeric[c]);
    }
    if (dataset) {
      return dataset.profile.columns.filter((c) =>
        /^(float|int)/.test(dataset.profile.dtypes[c] ?? "")
      );
    }
    return null;
  }, [simDataset, dataset]);

  /** Sim children never reach the backend; merge them into the integrity view
   *  so confirmed sim tests join the family and exploratory ones only bump
   *  the exploratory count. */
  const simRuns = useMemo(() => runs.filter(isSimulatedRun), [runs]);
  const mergedIntegrity = useMemo(
    () =>
      simRuns.length > 0 ? mergeSimIntegrity(integrity, simRuns) : integrity,
    [integrity, simRuns]
  );

  // Interpret each run and rerun once it is active. Slider drags create many
  // children, so wait until the active run settles. Simulated runs never
  // reach the backend, so they are never interpreted.
  const activeRunIdForInterpret =
    activeRun && !isSimulatedRun(activeRun) ? activeRun.id : null;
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
      mergedIntegrity.tests.find(
        (t) => t.hypothesis_id === activeRun.test?.hypothesis_id
      ) ?? null
    );
  }, [activeRun, mergedIntegrity.tests]);

  // Fetch comparison in fallback mode when activeRun & compareRunId differ
  useEffect(() => {
    // Simulated runs have no backend counterpart: skip the fetch and let
    // activeComparison derive null (its ids never match a fetched pair).
    if (!activeRun || isSimulatedRun(activeRun)) {
      return;
    }
    if (!compareRunId || compareRunId === activeRun.id) {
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
      setPreprocessing(emptyPreprocessing());
      setPreprocessingErrors({});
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
      setPreprocessing(emptyPreprocessing());
      setPreprocessingErrors({});
      setNotice("Switched to local mock Welch t-test fixture.");
    }
  }, [isMock]);

  const adoptDataset = useCallback(
    async (
      uploaded: DatasetUploadResponse,
      filename: string,
      preview: { headers: string[]; rows: string[][] } | null,
      csvText: string
    ) => {
      // Parse the CSV client-side so the preprocessing simulator can run
      // over the exact attached rows while the backend contract is absent.
      let parsedSim: SimDataset | null = null;
      if (csvText) {
        try {
          parsedSim = parseSimCsv(csvText);
        } catch {
          parsedSim = null;
        }
      }
      setSimDataset(parsedSim);
      setPreprocessing(emptyPreprocessing());
      setPreprocessingErrors({});
      setDataset(uploaded);
      setSessionId(uploaded.session_id);
      setDatasetFilename(filename);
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
        `Dataset "${filename}" profiled (${uploaded.profile.n} rows, ${uploaded.profile.columns.length} columns). Ask a question below to plan an analysis.`
      );
    },
    []
  );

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
        const [uploaded, preview, csvText] = await Promise.all([
          api.uploadDataset(file, sessionId ?? undefined, false),
          parseCsvSample(file),
          file.text().catch(() => ""),
        ]);
        await adoptDataset(uploaded, file.name, preview, csvText);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "CSV upload failed";
        setNotice(`Upload failed: ${msg}`);
      } finally {
        setIsUploading(false);
      }
    },
    [adoptDataset, isMock, sessionId]
  );

  const handleTextData = useCallback(
    async (text: string) => {
      setTextBusy(true);
      setNotice("Reading your text into a table…");
      try {
        const preview = await api.previewTextDataset(text, sessionId ?? undefined);
        setTextPreview(preview);
        setNotice(
          preview.status === "unreadable"
            ? "No measurable values found in that text. Edit it and try again."
            : `Read ${preview.rows.length} rows. Check the conversions, then confirm the table.`
        );
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Text preview failed";
        setNotice(`Could not read that text: ${msg}`);
      } finally {
        setTextBusy(false);
      }
    },
    [sessionId]
  );

  const handleConfirmText = useCallback(async () => {
    if (!textPreview) return;
    setTextBusy(true);
    try {
      const created = await api.confirmTextDataset(
        textPreview.preview_id,
        sessionId ?? undefined
      );
      await adoptDataset(
        created,
        "typed data",
        previewSample(textPreview),
        previewToCsv(textPreview)
      );
      setTextPreview(null);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Confirm failed";
      setNotice(`Could not save the table: ${msg}`);
    } finally {
      setTextBusy(false);
    }
  }, [adoptDataset, sessionId, textPreview]);

  const handleEditText = useCallback(() => {
    if (!textPreview) return;
    setCommandDraft((d) => ({ text: textPreview.text, key: d.key + 1 }));
    setTextPreview(null);
    setNotice("Edit the text below and press enter to read it again.");
    commandInputRef.current?.focus();
  }, [textPreview]);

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
        setPreprocessing(emptyPreprocessing());
        setPreprocessingErrors({});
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
        setPreprocessing(emptyPreprocessing());
        setPreprocessingErrors({});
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
    async (changedParams: Record<string, Scalar>, pp?: Preprocessing | null) => {
      if (!activeRun) return;
      setIsRerunning(true);
      setNotice(null);
      try {
        const effectivePp = pp ?? preprocessing;
        const ppActive = isPreprocessingActive(effectivePp);
        // While the backend contract is absent, preprocessing reruns — and
        // any rerun of a simulated base — stay on the labelled frontend
        // simulator over the attached dataset.
        const useSim =
          !preprocessingLive && (ppActive || isSimulatedRun(activeRun));

        let child: Result;
        if (useSim) {
          child = await api.rerunWithPreprocessing(
            activeRun,
            changedParams,
            effectivePp,
            { useMock: isMock, live: false, sim: simDatasetForRun }
          );
        } else if (ppActive && preprocessingLive) {
          child = await api.rerunWithPreprocessing(
            activeRun,
            changedParams,
            effectivePp,
            { useMock: isMock, live: true, sim: simDatasetForRun }
          );
        } else {
          child = await api.rerunWithParams(
            activeRun.id,
            changedParams,
            isMock
          );
        }

        setRuns((prev) => [...prev, child]);
        setActiveRunId(child.id);
        if (!isMock && !isSimulatedRun(child)) requestInterpretation(child.id);
        setCompareRunId(pinnedRunId ?? activeRun.id);
        setPreprocessingErrors({});
        // Simulated children never reach the backend: mergedIntegrity picks
        // them up client-side instead of refetching session integrity.
        if (!isSimulatedRun(child)) {
          const nextIntegrity = await api.getSessionIntegrity(
            child.session_id,
            isMock
          );
          setIntegrity(nextIntegrity);
        }
      } catch (err: unknown) {
        if (err instanceof PreprocessingRejectedError) {
          setPreprocessingErrors(err.fields);
          setNotice(`Preprocessing rejected: ${err.message}`);
        } else {
          const msg = err instanceof Error ? err.message : "Rerun failed";
          setNotice(`Rerun error: ${msg}`);
        }
      } finally {
        setIsRerunning(false);
      }
    },
    [
      activeRun,
      isMock,
      pinnedRunId,
      requestInterpretation,
      preprocessing,
      preprocessingLive,
      simDatasetForRun,
    ]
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
      if (!isMock && (!dataset || looksLikeData(text))) {
        void handleTextData(text);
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
    [
      activeRun,
      composeWithOpenUI,
      dataset,
      handleAskQuestion,
      handleTextData,
      handleUploadFile,
      isMock,
    ]
  );

  // --- Sensitivity sweep ------------------------------------------------------

  const sweepParamOptionsFor = useCallback(
    (result: Result): SweepParamOption[] => {
      const opts: SweepParamOption[] = [];
      for (const [key, p] of Object.entries(result.params)) {
        if (
          p.type === "number" &&
          p.editable &&
          typeof p.min === "number" &&
          typeof p.max === "number" &&
          p.max > p.min
        ) {
          opts.push({ value: key, label: key, min: p.min, max: p.max });
        }
      }
      // The simulator can sweep the outlier threshold while outlier removal
      // is enabled; the backend contract will expose the same param name.
      if (preprocessing.outliers) {
        const bounds = OUTLIER_BOUNDS[preprocessing.outliers.method];
        if (bounds) {
          opts.push({
            value: "outlier_threshold",
            label: "outlier_threshold",
            min: bounds.min,
            max: bounds.max,
            hint: "frontend sim",
          });
        }
      }
      return opts;
    },
    [preprocessing]
  );

  const sweepCurrentValueFor = useCallback(
    (result: Result, param: string): number | null => {
      if (param === "outlier_threshold") {
        return preprocessing.outliers?.threshold ?? null;
      }
      const p = result.params[param];
      return p && typeof p.value === "number" ? p.value : null;
    },
    [preprocessing]
  );

  const runSweep = useCallback(
    async (
      runId: string,
      param: string,
      values: number[]
    ): Promise<SweepResponse> => {
      const parent = runs.find((r) => r.id === runId);
      if (!parent) throw new Error("Unknown run for sweep");
      return api.sweep(parent, param, values, preprocessing, {
        useMock: isMock,
        live: preprocessingLive,
        sim: simDatasetForRun,
      });
    },
    [runs, preprocessing, preprocessingLive, isMock, simDatasetForRun]
  );

  const fallbackSweepOptions = useMemo(
    () => (activeRun ? sweepParamOptionsFor(activeRun) : []),
    [activeRun, sweepParamOptionsFor]
  );

  // The OpenUI runtime wraps the tool provider in a stable proxy, so
  // recreating it when the preprocessing draft changes is safe: queries are
  // never re-executed and tool calls dispatch to the latest instance.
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
        getPreprocessing: () => preprocessing,
        getSimDataset: () => simDatasetForRun,
        preprocessingLive: () => preprocessingLive,
      }),
    [isMock, compositionBase, preprocessing, simDatasetForRun, preprocessingLive]
  );

  const hostBridgeValue = useMemo<OpenUIHostContextValue>(
    () => ({
      source: toolProvider,
      onActiveRun: setActiveRunId,
      isMock,
      integrity: mergedIntegrity,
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
      preprocessing,
      onPreprocessingChange: (pp: Preprocessing) => {
        setPreprocessing(pp);
        setPreprocessingErrors({});
      },
      preprocessingErrors: panelPreprocessingErrors,
      preprocessingSteps: prepPlan.steps,
      preprocessingStepsLive: prepStepsLive,
      datasetColumns,
      numericDatasetColumns,
      preprocessingSupportFor: supportForMethod,
      sweepParamOptions: sweepParamOptionsFor,
      sweepCurrentValueFor,
      runSweep,
      onHostRerun: (params, pp) => {
        setComposeMode("fallback");
        setComposeReason("control has no reactive binding");
        void handleRerun(params, pp);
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
      mergedIntegrity,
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
      preprocessing,
      panelPreprocessingErrors,
      prepPlan.steps,
      prepStepsLive,
      datasetColumns,
      numericDatasetColumns,
      supportForMethod,
      sweepParamOptionsFor,
      sweepCurrentValueFor,
      runSweep,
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
        testCount={mergedIntegrity.session_test_count}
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

            {/* Live mode: plain-text data waiting for confirmation */}
            {!isMock && textPreview && (
              <div className="col-span-12">
                <TextPreviewCard
                  key={textPreview.preview_id}
                  preview={textPreview}
                  confirming={textBusy}
                  onConfirm={() => void handleConfirmText()}
                  onEdit={handleEditText}
                />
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
                    methodSpec={activeMethodSpec}
                    preprocessing={preprocessing}
                    onPreprocessingChange={(pp: Preprocessing) => {
                      setPreprocessing(pp);
                      setPreprocessingErrors({});
                    }}
                    preprocessingSupport={activePreprocessingSupport}
                    preprocessingErrors={panelPreprocessingErrors}
                    preprocessingSteps={prepPlan.steps}
                    preprocessingStepsLive={prepStepsLive}
                    datasetColumns={datasetColumns}
                    numericDatasetColumns={numericDatasetColumns}
                  />
                </div>

                {fallbackSweepOptions.length > 0 && (
                  <div className="col-span-12">
                    <SweepCard
                      key={`sweep-${activeRun.id}`}
                      result={activeRun}
                      paramOptions={fallbackSweepOptions}
                      currentValueFor={(param: string) =>
                        sweepCurrentValueFor(activeRun, param)
                      }
                      runSweep={runSweep}
                      isMock={isMock}
                      index={3}
                    />
                  </div>
                )}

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
          integrity={mergedIntegrity}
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
        key={commandDraft.key}
        initialText={commandDraft.text}
        inputRef={commandInputRef}
        pending={isUploading || isRunning || planning || textBusy}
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
