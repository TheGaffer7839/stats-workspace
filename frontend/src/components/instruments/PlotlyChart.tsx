"use client";

import { useEffect, useRef } from "react";
import type { Config, Data, Layout } from "plotly.js-dist-min";
import { PLOTLY_CONFIG } from "@/lib/plotlyTheme";

interface PlotlyChartProps {
  data: Data[];
  layout: Partial<Layout>;
  config?: Partial<Config>;
  className?: string;
  style?: React.CSSProperties;
}

export function PlotlyChart({
  data,
  layout,
  config,
  className = "w-full h-[260px]",
  style,
}: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const plotlyRef = useRef<typeof import("plotly.js-dist-min") | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function renderPlot() {
      if (!containerRef.current) return;
      if (!plotlyRef.current) {
        const mod = await import("plotly.js-dist-min");
        plotlyRef.current = mod;
      }
      if (cancelled || !containerRef.current) return;
      await plotlyRef.current.react(
        containerRef.current,
        data,
        layout,
        { ...PLOTLY_CONFIG, ...config }
      );
    }

    renderPlot();
    return () => {
      cancelled = true;
    };
  }, [data, layout, config]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    // A layout swap can detach the plot before Plotly's delayed resize runs.
    const visible = () => el.isConnected && el.clientWidth > 0 && el.clientHeight > 0;
    const observer = new ResizeObserver(async () => {
      if (!plotlyRef.current || !visible()) return;
      try {
        await plotlyRef.current.Plots.resize(el);
      } catch (error) {
        if (visible()) console.error("Plot resize failed", error);
      }
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      if (plotlyRef.current && el) {
        plotlyRef.current.purge(el);
      }
    };
  }, []);

  return <div ref={containerRef} className={className} style={style} />;
}
