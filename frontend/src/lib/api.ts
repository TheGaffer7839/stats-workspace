import {
  MOCK_INTEGRITY_SNAPSHOT,
  MOCK_SESSION_ID,
  MOCK_WELCH_RESULT,
  getMockRerunVariant,
} from "@/data/mockResult";
import type {
  CompareMetricRow,
  CompareResponse,
  DatasetUploadResponse,
  TextDatasetResponse,
  TextPreview,
  Design,
  IntegritySnapshot,
  Preprocessing,
  Result,
  Scalar,
  SweepResponse,
} from "@/types/result";
import type {
  Interpretation,
  MethodSpec,
  Plan,
  PlanConfirmation,
} from "@/types/plan";
import {
  PreprocessingRejectedError,
  mapBackendPreprocessingError,
} from "@/lib/preprocessing";
import {
  SimValidationError,
  simulateRerun,
  simulateSweep,
  type SimDataset,
} from "@/lib/sim";

export class PlanRejectedError extends Error {
  reasons: string[];
  constructor(reasons: string[]) {
    super("No valid candidate method");
    this.reasons = reasons;
    this.name = "PlanRejectedError";
  }
}

let methodsRequest: Promise<MethodSpec[]> | undefined;

// Default to Next.js rewrite proxy (/api/backend -> http://127.0.0.1:8000) to avoid browser CORS issues.
// Can be overridden with NEXT_PUBLIC_API_URL if CORS is enabled directly on the API.
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "/api/backend";

export const IS_MOCK_DEFAULT =
  process.env.NEXT_PUBLIC_USE_MOCK === "true";

export interface WorkspaceSnapshot {
  sessionId: string;
  runs: Result[];
  integrity: IntegritySnapshot;
  isMock: boolean;
}

const mockStore: {
  runs: Result[];
  counter: number;
} = {
  runs: [MOCK_WELCH_RESULT],
  counter: 1,
};

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        detail = errBody.detail
          .map((item) =>
            typeof item === "object" && item && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item)
          )
          .join("; ");
      }
    } catch {
      // keep fallback detail
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

function buildCompareFromResults(a: Result, b: Result): CompareResponse {
  const metricsMap = (r: Result) => {
    const out: Record<
      string,
      { value: number | string | null; unit?: string | null }
    > = {};
    for (const s of r.stats) {
      out[s.name] = { value: s.value, unit: s.unit };
    }
    if (r.test) {
      out.statistic = { value: r.test.statistic, unit: null };
      out.p = { value: r.test.p, unit: null };
      if (r.test.df != null) {
        out.df = { value: r.test.df, unit: null };
      }
    }
    return out;
  };

  const left = metricsMap(a);
  const right = metricsMap(b);
  const sameDesign =
    a.method === b.method &&
    a.design.sampling === b.design.sampling &&
    a.design.unit === b.design.unit &&
    JSON.stringify(a.design.variables) === JSON.stringify(b.design.variables) &&
    JSON.stringify((a.design.groups ?? []).map((g) => g.label)) ===
      JSON.stringify((b.design.groups ?? []).map((g) => g.label));

  const keys = Array.from(
    new Set([...Object.keys(left), ...Object.keys(right)])
  ).sort();
  const metrics: CompareMetricRow[] = keys.map((name) => {
    const x = left[name];
    const y = right[name];
    const comparable =
      sameDesign &&
      (x?.unit ?? null) === (y?.unit ?? null) &&
      typeof x?.value === "number" &&
      typeof y?.value === "number";

    const row: CompareMetricRow = { name, comparable };
    if (x) row.a = x.value;
    if (y) row.b = y.value;
    if (
      comparable &&
      typeof x?.value === "number" &&
      typeof y?.value === "number"
    ) {
      row.absolute_difference = Math.abs(x.value - y.value);
    }
    return row;
  });

  return { a, b, metrics };
}

export interface PreprocessingRerunContext {
  useMock: boolean;
  /** True when GET /methods reports preprocessing_support for this method. */
  live: boolean;
  /** Parsed attached dataset; required when the contract is not live. */
  sim: SimDataset | null;
}

async function readErrorDetail(response: Response): Promise<string> {
  let detail = `Request failed (${response.status})`;
  try {
    const errBody = (await response.json()) as { detail?: unknown };
    if (typeof errBody?.detail === "string") {
      detail = errBody.detail;
    } else if (Array.isArray(errBody?.detail)) {
      detail = errBody.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item)
        )
        .join("; ");
    }
  } catch {
    // keep fallback detail
  }
  return detail;
}

export const api = {
  isMockDefault(): boolean {
    return IS_MOCK_DEFAULT;
  },

  getMockWorkspace(): WorkspaceSnapshot {
    return {
      sessionId: MOCK_SESSION_ID,
      runs: [...mockStore.runs],
      integrity: MOCK_INTEGRITY_SNAPSHOT,
      isMock: true,
    };
  },

  async getSessionWorkspace(sessionId: string): Promise<WorkspaceSnapshot> {
    const [runs, integrity] = await Promise.all([
      this.getSessionHistory(sessionId, false),
      this.getSessionIntegrity(sessionId, false),
    ]);

    return {
      sessionId,
      runs,
      integrity,
      isMock: false,
    };
  },

  async interpretRun(id: string): Promise<Interpretation> {
    return requestJson<Interpretation>(
      `/runs/${encodeURIComponent(id)}/interpret`, { method: "POST" }
    );
  },

  async getMethods(): Promise<MethodSpec[]> {
    methodsRequest ??= requestJson<MethodSpec[]>("/methods").catch((err) => {
      methodsRequest = undefined;
      throw err;
    });
    return methodsRequest;
  },

  /** POST /plan. A 422 (no valid candidate) throws PlanRejectedError with the backend's reasons. */
  async createPlan(payload: {
    session_id: string;
    dataset_id: string;
    question: string;
  }): Promise<Plan> {
    const response = await fetch(`${API_BASE_URL}/plan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (response.status === 422) {
      let reasons: string[] = [];
      try {
        const body = (await response.json()) as { detail?: unknown };
        if (Array.isArray(body.detail)) {
          reasons = body.detail.map((item) =>
            typeof item === "string"
              ? item
              : typeof item === "object" && item && "msg" in item
                ? String((item as { msg: unknown }).msg)
                : JSON.stringify(item)
          );
        } else if (typeof body.detail === "string") {
          reasons = [body.detail];
        }
      } catch {
        // keep empty reasons
      }
      throw new PlanRejectedError(reasons.length ? reasons : ["No valid candidate method"]);
    }
    if (!response.ok) {
      let detail = `Planner failed (${response.status})`;
      try {
        const body = (await response.json()) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // keep fallback
      }
      throw new Error(detail);
    }
    return (await response.json()) as Plan;
  },

  async confirmPlan(planId: string, body: PlanConfirmation): Promise<Result> {
    return requestJson<Result>(`/plan/${encodeURIComponent(planId)}/confirm`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  async getRun(id: string, useMock = IS_MOCK_DEFAULT): Promise<Result> {
    if (useMock) {
      const found = mockStore.runs.find((r) => r.id === id);
      if (!found) throw new Error(`Mock run ${id} not found`);
      return found;
    }
    return requestJson<Result>(`/runs/${encodeURIComponent(id)}`);
  },

  async rerunWithParams(
    id: string,
    params: Record<string, Scalar>,
    useMock = IS_MOCK_DEFAULT
  ): Promise<Result> {
    if (useMock) {
      const parent =
        mockStore.runs.find((r) => r.id === id) ?? MOCK_WELCH_RESULT;
      mockStore.counter += 1;
      const suffix = (0x7f3a + mockStore.counter * 173)
        .toString(16)
        .slice(0, 4);
      const nextRun = getMockRerunVariant(parent, params, `r_${suffix}`);
      mockStore.runs = [...mockStore.runs, nextRun];
      return nextRun;
    }

    return requestJson<Result>(`/runs/${encodeURIComponent(id)}/rerun`, {
      method: "POST",
      body: JSON.stringify({ params }),
    });
  },

  /**
   * Rerun with the preprocessing contract (filters / outliers / transforms /
   * resampling). Routes to the real backend when GET /methods reports
   * `preprocessing_support` (ctx.live); otherwise falls back to the labelled
   * frontend simulator over the attached dataset. A 422 becomes a
   * PreprocessingRejectedError whose `fields` map points at the control that
   * caused it, so the UI can render the reason inline.
   */
  async rerunWithPreprocessing(
    parent: Result,
    params: Record<string, Scalar>,
    pp: Preprocessing,
    ctx: PreprocessingRerunContext
  ): Promise<Result> {
    if (ctx.live) {
      const response = await fetch(
        `${API_BASE_URL}/runs/${encodeURIComponent(parent.id)}/rerun`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            params: { ...params, preprocessing: pp },
          }),
        }
      );
      if (!response.ok) {
        const detail = await readErrorDetail(response);
        if (response.status === 422) {
          throw new PreprocessingRejectedError(
            mapBackendPreprocessingError(detail),
            detail
          );
        }
        throw new Error(detail);
      }
      return (await response.json()) as Result;
    }

    if (!ctx.sim) {
      throw new Error(
        "Preprocessing needs an attached dataset (simulator) or backend preprocessing_support."
      );
    }
    try {
      return simulateRerun({ parent, params, pp, ds: ctx.sim });
    } catch (err) {
      if (err instanceof SimValidationError) {
        throw new PreprocessingRejectedError(err.fields, err.message);
      }
      throw err;
    }
  },

  /**
   * POST /runs/{id}/sweep {param, values} → exploratory sensitivity points.
   * Falls back to the simulator (labelled exploratory, never counted as
   * tests) while the backend contract is absent.
   */
  async sweep(
    parent: Result,
    param: string,
    values: number[],
    pp: Preprocessing,
    ctx: PreprocessingRerunContext
  ): Promise<SweepResponse> {
    if (ctx.live) {
      const response = await fetch(
        `${API_BASE_URL}/runs/${encodeURIComponent(parent.id)}/sweep`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ param, values }),
        }
      );
      if (response.status === 404 && ctx.sim) {
        // Endpoint not deployed yet — keep the card working via the sim.
      } else if (!response.ok) {
        const detail = await readErrorDetail(response);
        if (response.status === 422) {
          throw new PreprocessingRejectedError(
            mapBackendPreprocessingError(detail),
            detail
          );
        }
        throw new Error(detail);
      } else {
        return (await response.json()) as SweepResponse;
      }
    }

    if (!ctx.sim) {
      throw new Error(
        "Sweep needs an attached dataset (simulator) or backend sweep support."
      );
    }
    return simulateSweep({ parent, param, values, pp, ds: ctx.sim });
  },

  async compareRuns(
    aId: string,
    bId: string,
    useMock = IS_MOCK_DEFAULT
  ): Promise<CompareResponse> {
    if (useMock) {
      const a = mockStore.runs.find((r) => r.id === aId) ?? MOCK_WELCH_RESULT;
      const b = mockStore.runs.find((r) => r.id === bId) ?? a;
      return buildCompareFromResults(a, b);
    }

    return requestJson<CompareResponse>(
      `/compare?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`
    );
  },

  async getSessionHistory(
    sessionId: string,
    useMock = IS_MOCK_DEFAULT
  ): Promise<Result[]> {
    if (useMock) {
      return [...mockStore.runs];
    }
    return requestJson<Result[]>(
      `/sessions/${encodeURIComponent(sessionId)}/history`
    );
  },

  async getSessionIntegrity(
    sessionId: string,
    useMock = IS_MOCK_DEFAULT
  ): Promise<IntegritySnapshot> {
    if (useMock) {
      return MOCK_INTEGRITY_SNAPSHOT;
    }
    return requestJson<IntegritySnapshot>(
      `/sessions/${encodeURIComponent(sessionId)}/integrity`
    );
  },

  async uploadDataset(
    file: File,
    sessionId?: string,
    useMock = IS_MOCK_DEFAULT
  ): Promise<DatasetUploadResponse> {
    if (useMock) {
      throw new Error(
        "Mock mode active: switch to Live Backend mode to upload CSVs via POST /datasets."
      );
    }

    const form = new FormData();
    form.append("file", file);
    if (sessionId) form.append("session_id", sessionId);

    return requestJson<DatasetUploadResponse>("/datasets", {
      method: "POST",
      body: form,
    });
  },

  async previewTextDataset(
    text: string,
    sessionId?: string
  ): Promise<TextPreview> {
    return requestJson<TextPreview>("/datasets/from-text", {
      method: "POST",
      body: JSON.stringify({ text, session_id: sessionId ?? null }),
    });
  },

  async confirmTextDataset(
    previewId: string,
    sessionId?: string
  ): Promise<TextDatasetResponse> {
    return requestJson<TextDatasetResponse>(
      `/datasets/from-text/${encodeURIComponent(previewId)}/confirm`,
      {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId ?? null }),
      }
    );
  },

  async createRun(
    payload: {
      dataset_id: string;
      method: string;
      question: string;
      design: Design;
      params?: Record<string, Scalar>;
    },
    useMock = IS_MOCK_DEFAULT
  ): Promise<Result> {
    if (useMock) {
      throw new Error(
        "Mock mode active: switch to Live Backend mode to run POST /runs."
      );
    }

    return requestJson<Result>("/runs", {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        params: payload.params ?? {},
      }),
    });
  },
};
