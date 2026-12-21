// Adapted from React Bits Stroke Text (see LICENSE.md).
// The native label sizes the SVG and remains available to assistive technology.
import styles from "./strokeText.module.css";

export default function StrokeText({text}: {text: string}) {
  return <span className={styles.phrase} onPointerEnter={event => {
    const animations = event.currentTarget.getAnimations({ subtree: true });
    if (animations.every(animation => animation.playState === "finished")) {
      for (const animation of animations) animation.play();
    }
  }}>
    <span className={styles.label}>{text}</span>
    <svg aria-hidden="true" className={styles.art} width="100%" height="1em">
      <text fill="none" stroke="currentColor" strokeWidth=".022em" strokeLinejoin="round">
        {Array.from(text, (char, i) =>
          <tspan key={i} style={{animationDelay: i * 32 + "ms"}}>{char}</tspan>
        )}
      </text>
      <text className={styles.fill} fill="currentColor">{text}</text>
    </svg>
  </span>;
}
