import type { Config, Layout } from "plotly.js-dist-min";

export const LAB_COLORS = {
  bg0: "#07090C",
  bg1: "#0D1117",
  bg2: "#141A22",
  line: "#1F2833",
  grid: "rgba(31, 40, 51, 0.55)",
  textHi: "#E6EDF3",
  textMid: "#8B98A8",
  textLo: "#55606E",
  accent: "#54A9ED",
  runA: "#54A9ED",
  runB: "#C8DDF0",
  ok: "#4ADE80",
  warn: "#FBBF24",
  fail: "#FB7185",
  unknown: "#94A3B8",
} as const;

export const PLOTLY_COLORWAY = [LAB_COLORS.runA, LAB_COLORS.runB];

export const PLOTLY_CONFIG: Partial<Config> = {
  displayModeBar: false,
  responsive: true,
  staticPlot: false,
};

export function createPlotlyLayout(
  overrides: Partial<Layout> = {}
): Partial<Layout> {
  return {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    colorway: PLOTLY_COLORWAY,
    showlegend: false,
    font: {
      family: "var(--font-geist-mono), ui-monospace, monospace",
      size: 11,
      color: LAB_COLORS.textMid,
    },
    margin: { l: 48, r: 20, t: 16, b: 36 },
    hoverlabel: {
      bgcolor: LAB_COLORS.bg2,
      bordercolor: LAB_COLORS.line,
      font: {
        family: "var(--font-geist-mono), ui-monospace, monospace",
        size: 11,
        color: LAB_COLORS.textHi,
      },
    },
    transition: {
      duration: 300,
      easing: "cubic-in-out",
    },
    ...overrides,
    xaxis: {
      gridcolor: LAB_COLORS.grid,
      zerolinecolor: LAB_COLORS.line,
      linecolor: LAB_COLORS.line,
      tickfont: {
        family: "var(--font-geist-mono), ui-monospace, monospace",
        size: 11,
        color: LAB_COLORS.textMid,
      },
      title: {
        font: {
          family: "var(--font-geist-sans), sans-serif",
          size: 12,
          color: LAB_COLORS.textMid,
        },
      },
      ...overrides.xaxis,
    },
    yaxis: {
      gridcolor: LAB_COLORS.grid,
      zerolinecolor: LAB_COLORS.line,
      linecolor: LAB_COLORS.line,
      tickfont: {
        family: "var(--font-geist-mono), ui-monospace, monospace",
        size: 11,
        color: LAB_COLORS.textMid,
      },
      title: {
        font: {
          family: "var(--font-geist-sans), sans-serif",
          size: 12,
          color: LAB_COLORS.textMid,
        },
      },
      ...overrides.yaxis,
    },
  };
}
