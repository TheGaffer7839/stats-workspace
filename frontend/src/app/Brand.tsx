import Link from "next/link";
import styles from "./brand.module.css";

export default function Brand() {
  return <Link href="/" aria-label="Breakpoint home" className={styles.brand}><span className={styles.icon}><i/><i/></span>Breakpoint<span className={styles.dot}>.</span></Link>;
}
