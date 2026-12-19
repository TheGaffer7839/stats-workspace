"use client";
import {useRef, type CSSProperties, type ReactNode} from "react";
import styles from "./spotlightCard.module.css";

/**
 * React Bits SpotlightCard (https://reactbits.dev/components/spotlight-card)
 * Subtle cursor-following radial spotlight using CSS custom properties and compositor-only opacity.
 */
export default function SpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(79, 70, 229, 0.08)",
  style,
}: {
  children: ReactNode;
  className?: string;
  spotlightColor?: string;
  style?: CSSProperties;
}) {
  const divRef = useRef<HTMLDivElement>(null);

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = divRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    el.style.setProperty("--mouse-x", `${e.clientX - rect.left}px`);
    el.style.setProperty("--mouse-y", `${e.clientY - rect.top}px`);
  };

  return (
    <div
      ref={divRef}
      onMouseMove={handleMouseMove}
      className={`${styles.card} ${className}`.trim()}
      style={{"--spotlight-color": spotlightColor, ...style} as CSSProperties}
    >
      {children}
    </div>
  );
}
