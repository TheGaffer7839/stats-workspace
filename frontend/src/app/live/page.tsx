import styles from "../start.module.css";
import {Suspense} from "react";
import {InvestigationPage} from "./LiveInvestigation";

export default function Live() {
  return <Suspense fallback={<main className={styles.page}><p className={styles.body}>Reading the investigation…</p></main>}><InvestigationPage/></Suspense>;
}
