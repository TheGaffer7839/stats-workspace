"use client";
import Link from "next/link";
import {usePathname} from "next/navigation";
import ThemeToggle from "./ThemeToggle";
import styles from "./brand.module.css";

export default function Brand() {
  const pathname = usePathname();
  return <span className={styles.row}>
    <Link
      href="/"
      aria-label="Breakpoint home"
      className={styles.brand}
      onClick={(e) => {
        // Already on "/" (e.g. looking at an answer): a soft link would keep the answer on screen.
        // Load a fresh home page instead, so the logo always takes you back to the start.
        if (pathname === "/" && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
          e.preventDefault();
          // A full load is the point here: it clears the answer state that a soft navigation keeps.
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination
          window.location.assign("/");
        }
      }}
    ><span className={styles.icon}><i/><i/></span>Breakpoint<span className={styles.dot}>.</span></Link>
    <ThemeToggle/>
  </span>;
}
