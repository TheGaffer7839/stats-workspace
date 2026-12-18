import type { Sampling, Scalar } from "./result";

/** One entry of GET /methods (registry catalogue). */
export interface MethodParamSpec {
  type: string;
  default: Scalar | null;
  required: boolean;
  min: number | null;
  max: number | null;
  exclusive_min: boolean;
  exclusive_max: boolean;
  choices: Scalar[] | null;
  step: number | null;
  editable: boolean;
}

export interface MethodSpec {
  id: string;
  category: string;
  inferential: boolean;
  required_roles: Record<string, "numeric" | "categorical" | "binary">;
  compatible_designs: Sampling[];
  params_schema: Record<string, MethodParamSpec>;
  description: string;
  /**
   * Optional registry flag (new contract): which preprocessing steps this
   * method supports. Shape is loose on purpose — normalize with
   * `methodSupportsPreprocessing` in lib/preprocessing.ts. Absent on older
   * backends, which is how the frontend knows to fall back to the sim.
   */
  preprocessing_support?: unknown;
}

/** POST /plan response. */
export interface PlanCandidate {
  method: string;
  why: string;
  column_roles: Record<string, string>;
  params: Record<string, unknown>;
  rank: number;
}

export interface PlanClarification {
  id: string;
  text: string;
  options?: string[] | null;
}

export interface Plan {
  plan_id: string;
  question: string;
  interpretation: string;
  candidates: PlanCandidate[];
  proposed_design: {
    sampling: Sampling;
    unit?: string | null;
    reasoning: string;
  };
  clarifying_questions: PlanClarification[];
  assumptions_to_state: string[];
}

/** POST /plan/{plan_id}/confirm body. */
export interface PlanConfirmation {
  candidate_rank: number;
  design?: { sampling?: Sampling; unit?: string | null };
  answers?: Record<string, string>;
  column_roles?: Record<string, string>;
}

/** POST /runs/{id}/interpret response. */
export interface Interpretation {
  tldr: string;
  technical: string;
  caveats: string[];
  warning: boolean;
}

export type InterpretationState =
  | { status: "loading" }
  | { status: "ready"; data: Interpretation }
  | { status: "unavailable" };
