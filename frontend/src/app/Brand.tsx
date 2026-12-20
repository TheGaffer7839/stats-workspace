import Link from "next/link";
import ThemeToggle from "./ThemeToggle";
import styles from "./brand.module.css";

export default function Brand() {
  return <span className={styles.row}>
    <Link href="/" aria-label="Breakpoint home" className={styles.brand}><span className={styles.icon}><i/><i/></span>Breakpoint<span className={styles.dot}>.</span></Link>
    <ThemeToggle/>
  </span>;
}
