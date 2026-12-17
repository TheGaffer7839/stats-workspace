"use client";

import { useEffect, useRef, useState } from "react";

interface NumberRollProps {
  value: number | null | undefined;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  nullReason?: string;
  className?: string;
}

export function NumberRoll({
  value,
  decimals = 4,
  prefix = "",
  suffix = "",
  nullReason = "Not available for this method",
  className = "",
}: NumberRollProps) {
  const numericValue =
    value !== null && value !== undefined && Number.isFinite(value)
      ? value
      : null;

  const [animState, setAnimState] = useState<{
    target: number;
    current: number;
  } | null>(null);
  const prevRef = useRef<number | null>(numericValue);

  useEffect(() => {
    if (numericValue === null) {
      prevRef.current = null;
      return;
    }

    const startVal = prevRef.current;
    if (startVal === null || startVal === numericValue) {
      prevRef.current = numericValue;
      return;
    }

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (reducedMotion) {
      prevRef.current = numericValue;
      return;
    }

    const duration = 400;
    const startTime = performance.now();
    let frameId = 0;

    const tick = (now: number) => {
      const t = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      const current = startVal + (numericValue - startVal) * eased;
      setAnimState({ target: numericValue, current });
      if (t < 1) {
        frameId = requestAnimationFrame(tick);
      } else {
        prevRef.current = numericValue;
        setAnimState(null);
      }
    };

    frameId = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frameId);
      prevRef.current = numericValue;
    };
  }, [numericValue]);

  if (numericValue === null) {
    return (
      <span
        className={`font-mono-num text-text-lo cursor-help ${className}`}
        title={nullReason}
      >
        —
      </span>
    );
  }

  const shown =
    animState && animState.target === numericValue
      ? animState.current
      : numericValue;

  return (
    <span className={`font-mono-num ${className}`}>
      {prefix}
      {shown.toFixed(decimals)}
      {suffix}
    </span>
  );
}
