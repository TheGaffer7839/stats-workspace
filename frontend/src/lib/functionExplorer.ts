/**
 * Function explorer: a fixed whitelist of function families evaluated with
 * plain numeric code. Text never becomes code: routing only picks a family
 * name from this table, and curve values never come from a language model.
 */

export type FunctionFamily = "sigmoid" | "exponential" | "logarithmic" | "polynomial";

export const FUNCTION_FAMILIES: FunctionFamily[] = [
  "sigmoid",
  "exponential",
  "logarithmic",
  "polynomial",
];

export interface CoefficientSpec {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  initial: number;
}

export type Coefficients = Record<string, number>;

interface FamilyDef {
  label: string;
  domain: [number, number];
  coefficients: (degree: number) => CoefficientSpec[];
  evaluate: (c: Coefficients, x: number) => number;
  formula: (c: Coefficients, degree: number) => string;
}

const fmt = (v: number) => {
  const r = Math.round(v * 100) / 100;
  return Object.is(r, -0) ? "0" : String(r);
};
const signed = (v: number) => (v < 0 ? `− ${fmt(-v)}` : `+ ${fmt(v)}`);

const FAMILIES: Record<FunctionFamily, FamilyDef> = {
  sigmoid: {
    label: "Sigmoid (logistic curve)",
    domain: [-10, 10],
    coefficients: () => [
      { key: "L", label: "L · ceiling", min: 0.5, max: 5, step: 0.1, initial: 1 },
      { key: "k", label: "k · steepness", min: 0.1, max: 5, step: 0.1, initial: 1 },
      { key: "x0", label: "x₀ · midpoint", min: -5, max: 5, step: 0.1, initial: 0 },
    ],
    evaluate: (c, x) => c.L / (1 + Math.exp(-c.k * (x - c.x0))),
    formula: (c) => `f(x) = ${fmt(c.L)} / (1 + e^(−${fmt(c.k)}·(x ${signed(-c.x0)})))`,
  },
  exponential: {
    label: "Exponential",
    domain: [-3, 3],
    coefficients: () => [
      { key: "a", label: "a · scale", min: -3, max: 3, step: 0.1, initial: 1 },
      { key: "b", label: "b · rate", min: -2, max: 2, step: 0.05, initial: 0.8 },
      { key: "c", label: "c · offset", min: -5, max: 5, step: 0.1, initial: 0 },
    ],
    evaluate: (c, x) => c.a * Math.exp(c.b * x) + c.c,
    formula: (c) => `f(x) = ${fmt(c.a)}·e^(${fmt(c.b)}·x) ${signed(c.c)}`,
  },
  logarithmic: {
    label: "Logarithmic",
    domain: [0.05, 10],
    coefficients: () => [
      { key: "a", label: "a · scale", min: -3, max: 3, step: 0.1, initial: 1 },
      { key: "b", label: "b · stretch", min: 0.1, max: 5, step: 0.1, initial: 1 },
      { key: "c", label: "c · offset", min: -5, max: 5, step: 0.1, initial: 0 },
    ],
    evaluate: (c, x) => (c.b * x > 0 ? c.a * Math.log(c.b * x) + c.c : NaN),
    formula: (c) => `f(x) = ${fmt(c.a)}·ln(${fmt(c.b)}·x) ${signed(c.c)}`,
  },
  polynomial: {
    label: "Polynomial",
    domain: [-5, 5],
    coefficients: (degree) =>
      [
        { key: "c0", label: "c₀ · constant", min: -10, max: 10, step: 0.1, initial: 0 },
        { key: "c1", label: "c₁ · x", min: -5, max: 5, step: 0.1, initial: 1 },
        { key: "c2", label: "c₂ · x²", min: -2, max: 2, step: 0.05, initial: 0.5 },
        { key: "c3", label: "c₃ · x³", min: -1, max: 1, step: 0.01, initial: -0.1 },
      ].slice(0, clampDegree(degree) + 1),
    evaluate: (c, x) =>
      (c.c0 ?? 0) + (c.c1 ?? 0) * x + (c.c2 ?? 0) * x * x + (c.c3 ?? 0) * x * x * x,
    formula: (c, degree) => {
      const d = clampDegree(degree);
      const terms = [`${fmt(c.c0 ?? 0)}`];
      if (d >= 1) terms.push(`${signed(c.c1 ?? 0)}·x`);
      if (d >= 2) terms.push(`${signed(c.c2 ?? 0)}·x²`);
      if (d >= 3) terms.push(`${signed(c.c3 ?? 0)}·x³`);
      return `f(x) = ${terms.join(" ")}`;
    },
  },
};

export function clampDegree(degree: number | null | undefined): number {
  const d = Math.round(Number(degree ?? 3));
  return Number.isFinite(d) ? Math.min(3, Math.max(1, d)) : 3;
}

export function familyLabel(family: FunctionFamily): string {
  return FAMILIES[family].label;
}

export function coefficientSpecs(family: FunctionFamily, degree = 3): CoefficientSpec[] {
  return FAMILIES[family].coefficients(degree);
}

export function initialCoefficients(family: FunctionFamily, degree = 3): Coefficients {
  return Object.fromEntries(
    coefficientSpecs(family, degree).map((s) => [s.key, s.initial])
  );
}

export function formatFormula(family: FunctionFamily, c: Coefficients, degree = 3): string {
  return FAMILIES[family].formula(c, degree);
}

/** Sample the curve on the family's fixed domain. Non-finite values become null gaps. */
export function sampleCurve(
  family: FunctionFamily,
  c: Coefficients,
  points = 241
): { x: number[]; y: (number | null)[] } {
  const [lo, hi] = FAMILIES[family].domain;
  const xs: number[] = [];
  const ys: (number | null)[] = [];
  for (let i = 0; i < points; i++) {
    const x = lo + ((hi - lo) * i) / (points - 1);
    const y = FAMILIES[family].evaluate(c, x);
    xs.push(x);
    ys.push(Number.isFinite(y) && Math.abs(y) < 1e6 ? y : null);
  }
  return { x: xs, y: ys };
}

const FAMILY_KEYWORDS: [FunctionFamily, RegExp][] = [
  ["sigmoid", /\b(sigmoid|logistic (curve|function)|s[- ]curve)\b/i],
  ["exponential", /\b(exponential|exp)\b/i],
  ["logarithmic", /\b(logarithm(ic)?|log|ln)\b/i],
  ["polynomial", /\b(polynomial|quadratic|cubic|parabola|linear function)\b/i],
];

const EXPLORER_INTENT = /\b(function|curve|explore|plot|graph|draw|visuali[sz]e)\b/i;

/** Keyword routing only. Returns null unless the text names a whitelisted family. */
export function routeFunctionRequest(
  text: string
): { family: FunctionFamily; degree: number } | null {
  if (!EXPLORER_INTENT.test(text)) return null;
  for (const [family, re] of FAMILY_KEYWORDS) {
    if (re.test(text)) {
      let degree = 3;
      if (family === "polynomial") {
        if (/\blinear\b/i.test(text)) degree = 1;
        else if (/\b(quadratic|parabola)\b/i.test(text)) degree = 2;
      }
      return { family, degree };
    }
  }
  return null;
}
