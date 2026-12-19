"use client";
import {useEffect, useRef} from "react";
import {useMotionValue, useSpring} from "framer-motion";

/**
 * React Bits CountUp (https://reactbits.dev/text-animations/count-up)
 * Spring-eased numeric counter using framer-motion + Intl.NumberFormat.
 * Updates DOM text directly (no React re-render per frame) and honors prefers-reduced-motion.
 */
export default function CountUp({
  to,
  from = 0,
  duration = 0.7,
  format,
  className,
}: {
  to: number;
  from?: number;
  duration?: number;
  format?: (n: number) => string;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const motionValue = useMotionValue(from);
  const damping = 20 + 40 * (1 / Math.max(duration, 0.2));
  const stiffness = 100 * (1 / Math.max(duration, 0.2));
  const springValue = useSpring(motionValue, {damping, stiffness});

  const renderVal = (n: number) =>
    format ? format(n) : new Intl.NumberFormat("en", {maximumFractionDigits: 2}).format(n);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!Number.isFinite(to) || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      el.textContent = renderVal(to);
      return;
    }
    el.textContent = renderVal(from);
    motionValue.set(from);
    const id = requestAnimationFrame(() => motionValue.set(to));
    return () => cancelAnimationFrame(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [to, from, motionValue]);

  useEffect(() => {
    return springValue.on("change", latest => {
      if (ref.current) {
        ref.current.textContent = renderVal(Math.abs(latest - to) < 1e-4 ? to : latest);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [springValue, to]);

  return <span ref={ref} className={className}>{renderVal(to)}</span>;
}
