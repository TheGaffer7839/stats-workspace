import type { ToolSpec } from "@openuidev/lang-core";
import { api } from "@/lib/api";
import type { CompareResponse, IntegritySnapshot, Result, Scalar } from "@/types/result";

export const OPENUI_TOOL_SPECS: ToolSpec[] = [
  {
    name: "get_result",
    description:
      "Fetch a statistical Result object by run_id from GET /api/backend/runs/{run_id}. Returns id, parent_id, session_id, question, method, status, design, params, stats, effect, test, assumptions, alternatives, data_issues, data, views, and provenance.",
    inputSchema: {
      type: "object",
      properties: {
        run_id: {
          type: "string",
          description: "The run ID to fetch.",
        },
      },
      required: ["run_id"],
    },
    outputSchema: {
      type: "object",
      properties: {
        id: { type: "string" },
        parent_id: { type: ["string", "null"] },
        session_id: { type: "string" },
        question: { type: "string" },
        method: { type: "string" },
        status: { type: "string" },
        design: { type: "object" },
        params: { type: "object" },
        stats: { type: "array" },
        effect: { type: ["object", "null"] },
        test: { type: ["object", "null"] },
        assumptions: { type: "array" },
        data_issues: { type: ["object", "null"] },
        data: { type: "object" },
        views: { type: "array" },
        provenance: { type: "object" },
      },
    },
    annotations: { readOnlyHint: true },
  },
  {
    name: "rerun",
    description:
      "Re-execute an existing run with updated parameter values (e.g. confidence_level, group_a, group_b) via POST /api/backend/runs/{run_id}/rerun. Returns a child Result (or the base Result if parameters match the base run unchanged).",
    inputSchema: {
      type: "object",
      properties: {
        run_id: {
          type: "string",
          description: "Base run ID to rerun.",
        },
        params: {
          type: "object",
          description: "Updated parameter map, e.g. { confidence_level: 0.9 }.",
        },
        confidence_level: {
          type: "number",
          description: "Optional confidence level shorthand (0.5 to 0.999).",
        },
        group_a: {
          type: "string",
          description: "Optional group A contrast label.",
        },
        group_b: {
          type: "string",
          description: "Optional group B contrast label.",
        },
      },
      required: ["run_id"],
    },
    outputSchema: {
      type: "object",
      description: "Child Result object with updated CI/stats and parent_id.",
    },
    annotations: { readOnlyHint: false },
  },
  {
    name: "compare",
    description:
      "Compare two runs side-by-side via GET /api/backend/compare?a={a}&b={b}. Returns { a, b, metrics } with comparable flags and absolute_difference.",
    inputSchema: {
      type: "object",
      properties: {
        a: { type: "string", description: "Baseline run ID A." },
        b: { type: "string", description: "Revised run ID B." },
      },
      required: ["a", "b"],
    },
    outputSchema: {
      type: "object",
      properties: {
        a: { type: "object" },
        b: { type: "object" },
        metrics: { type: "array" },
      },
    },
    annotations: { readOnlyHint: true },
  },
  {
    name: "get_integrity",
    description:
      "Fetch live session multiplicity and integrity state via GET /api/backend/sessions/{session_id}/integrity.",
    inputSchema: {
      type: "object",
      properties: {
        session_id: { type: "string", description: "Active session ID." },
      },
      required: ["session_id"],
    },
    outputSchema: {
      type: "object",
      properties: {
        family_id: { type: "string" },
        correction_revision: { type: "number" },
        family_n: { type: "number" },
        session_test_count: { type: "number" },
        tests: { type: "array" },
        warnings: { type: "array" },
      },
    },
    annotations: { readOnlyHint: true },
  },
  {
    name: "interpret",
    description:
      "Optional interpretation of the original run only. Use a fixed run_id, never a reactive child ID.",
    inputSchema: {
      type: "object",
      properties: {
        run_id: { type: "string", description: "Run ID to interpret." },
      },
      required: ["run_id"],
    },
    outputSchema: {
      type: "object",
      properties: {
        run_id: { type: "string" },
        tldr: { type: "string" },
        technical: { type: "string" },
        caveats: { type: "array" },
      },
    },
    annotations: { readOnlyHint: true },
  },
];

export interface ToolProviderCallbacks {
  useMock: boolean;
  base: Result | null;
  onRunFetched?: (result: Result) => void;
  onRerunCreated?: (child: Result) => void;
  onIntegrityFetched?: (integrity: IntegritySnapshot) => void;
  onCompareFetched?: (comparison: CompareResponse) => void;
}

function normalizeRerunParams(
  args: Record<string, unknown>
): Record<string, Scalar> {
  const out: Record<string, Scalar> = {};
  const nested =
    args.params && typeof args.params === "object"
      ? (args.params as Record<string, unknown>)
      : {};

  for (const [k, v] of Object.entries(nested)) {
    if (
      typeof v === "string" ||
      typeof v === "number" ||
      typeof v === "boolean"
    ) {
      out[k] = v;
    }
  }

  for (const key of ["confidence_level", "group_a", "group_b"] as const) {
    const val = args[key];
    if (
      typeof val === "string" ||
      typeof val === "number" ||
      typeof val === "boolean"
    ) {
      out[key] = val;
    }
  }
  return out;
}

function paramsMatchRun(
  run: Result,
  nextParams: Record<string, Scalar>
): boolean {
  const entries = Object.entries(nextParams);
  if (entries.length === 0) return true;
  return entries.every(([k, v]) => {
    const existing = run.params[k]?.value;
    if (typeof v === "number" && typeof existing === "number") {
      return Math.abs(v - existing) < 1e-6;
    }
    return existing === v;
  });
}

export function createBackendToolProvider(callbacks: ToolProviderCallbacks) {
  const runCache = new Map<string, Result>();
  const rerunCache = new Map<string, Result>();

  const comparisons = new Map<string, CompareResponse>();
  let baseRequest: Promise<Result> | undefined;
  const summaries = new Map<string, string>();
  let interpretation: Promise<unknown> | undefined;

  const fetchRun = async (runId: string): Promise<Result> => {
    const cached = runCache.get(runId);
    if (cached) return cached;
    if (runId !== callbacks.base?.id) throw new Error("Unknown workspace run");
    baseRequest ??= api.getRun(runId, callbacks.useMock).then((res) => {
      runCache.set(runId, res);
      callbacks.onRunFetched?.(res);
      return res;
    });
    return baseRequest;
  };

  const tools = {
    get_result: async (args: Record<string, unknown>) => {
      const runId = String(args.run_id ?? "");
      if (!runId) throw new Error("get_result requires run_id");
      return fetchRun(runId);
    },

    rerun: async (args: Record<string, unknown>) => {
      const runId = String(args.run_id ?? "");
      if (!runId) throw new Error("rerun requires run_id");

      if (runId !== callbacks.base?.id) throw new Error("Invalid rerun base");
      const base = await fetchRun(runId);
      const nextParams = normalizeRerunParams(args);

      // Keep group_a and group_b distinct when only one was supplied
      if (
        nextParams.group_a &&
        !nextParams.group_b &&
        base.design.groups?.length === 2
      ) {
        const other = base.design.groups.find(
          (g) => g.label !== String(nextParams.group_a)
        )?.label;
        if (other) nextParams.group_b = other;
      }

      // Avoid creating a redundant child run when reactive defaults match base params
      if (paramsMatchRun(base, nextParams)) {
        return base;
      }

      const cacheKey = `${runId}:${JSON.stringify(
        Object.entries(nextParams).sort()
      )}`;
      const existingChild = rerunCache.get(cacheKey);
      if (existingChild) return existingChild;

      const child = await api.rerunWithParams(
        runId,
        nextParams,
        callbacks.useMock
      );
      rerunCache.set(cacheKey, child);
      runCache.set(child.id, child);
      callbacks.onRerunCreated?.(child);

      // Refresh live session integrity after rerun
      api
        .getSessionIntegrity(child.session_id, callbacks.useMock)
        .then((integ) => callbacks.onIntegrityFetched?.(integ))
        .catch(() => {});

      return child;
    },

    compare: async (args: Record<string, unknown>) => {
      const a = String(args.a ?? "");
      const b = String(args.b ?? "");
      if (!a || !b) throw new Error("compare requires both a and b run IDs");
      if (!runCache.has(a) || !runCache.has(b)) throw new Error("Unknown comparison");
      const cmp = await api.compareRuns(a, b, callbacks.useMock);
      comparisons.set(a + ":" + b, cmp);
      callbacks.onCompareFetched?.(cmp);
      return cmp;
    },

    get_integrity: async (args: Record<string, unknown>) => {
      const sessionId = String(args.session_id ?? "");
      if (!sessionId || sessionId !== callbacks.base?.session_id) throw new Error("get_integrity requires session_id");
      const integ = await api.getSessionIntegrity(sessionId, callbacks.useMock);
      callbacks.onIntegrityFetched?.(integ);
      return integ;
    },

    interpret: async (args: Record<string, unknown>) => {
      const runId = String(args.run_id ?? "");
      // A reactive child must never initiate a language model call.
      if (callbacks.useMock || runId !== callbacks.base?.id) return {};
      interpretation ??= api.interpretRun(runId).then((text) => {
        summaries.set(runId, text.tldr);
        return { ...text, run_id: runId };
      }).catch(() => ({}));
      return interpretation;
    },
  };

  // A program can supply references, never the content of a result or comparison.
  return {
    tools,
    result: (id: string) => runCache.get(id),
    comparison: (a: string, b: string) => comparisons.get(a + ":" + b),
    summary: (id: string) => summaries.get(id),
  };
}
