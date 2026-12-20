import {Suspense} from "react";
import {InvestigationPage} from "./LiveInvestigation";

export default function Live() {
  return <Suspense fallback={<p>Reading the investigation…</p>}><InvestigationPage/></Suspense>;
}
