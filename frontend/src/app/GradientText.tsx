import styles from "./gradientText.module.css";

// Inspired by React Bits Gradient Text. Keep this inline so the heading wraps naturally.
export default function GradientText({children}: {children: string}) {
  return <em className={styles.phrase} onPointerEnter={event => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    for (const animation of event.currentTarget.getAnimations()) {
      if (animation.playState === "finished") {
        animation.currentTime = 0;
        animation.play();
      }
    }
  }}>{children}</em>;
}
