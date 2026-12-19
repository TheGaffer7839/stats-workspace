import Link from "next/link";
import styles from "./brand.module.css";

export default function Brand() {
  return <Link href="/" aria-label="Breakpoint home" className={styles.brand} translate="no"><span className={styles.icon} aria-hidden="true"><i/><i/></span>Breakpoint<span className={styles.dot}>.</span></Link>;
}
