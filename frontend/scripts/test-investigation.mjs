import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import ts from "typescript";

const require=createRequire(import.meta.url);
const source=readFileSync(new URL("../src/app/investigation-spec.ts",import.meta.url),"utf8");
const harness={exports:{}};
new Function("require","exports","module",ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(require,harness.exports, harness);
const {validReport,defaultProgram,planProgram,footballProgram}=harness.exports;
for(const text of [
 defaultProgram,
 'root = Report([v,w,b], "split")\nv = Verdict()\nw = Weighting()\nb = SeasonBars()',
 'root = Report([SeasonBars(), Weighting(), Verdict()])',
]) assert.equal(validReport(text),true,text);
for(const text of [
 'root = Report([Records()])',
 'root = Report([Verdict(), Weighting(), Weighting()])',
 'root = Report([Verdict(), Weighting(), Fake()])',
 'root = Report([Verdict(), Weighting(), x])',
 'root = Report([Verdict(), Weighting()]',
 'root = Report([Verdict(), Weighting(), FootballVerdict()])',
]) assert.equal(validReport(text),false,text);
console.log("9 generated-report checks passed");
assert.equal(validReport(planProgram,"plans"),true)
assert.equal(validReport(defaultProgram,"plans"),false)
assert.equal(validReport(planProgram),false)
assert.equal(validReport('root = Report([PlanVerdict(), Duration(), PlanPrices()])',"plans"),false)
assert.equal(validReport('root = Report([PlanVerdict(), Duration(), CostCurve(), Schedule(), PlanPrices()], "split")',"plans"),true)
console.log("5 subscription report checks passed");
// Football reports: required instruments, optional breakdowns, strict kind separation.
for(const text of [
 footballProgram,
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve()])',
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), TierTable(), OpponentMix()], "stack")',
 'root = Report([AdjustmentControl(), FootballVerdict(), OpponentMix(), CutoffCurve(), TierTable()], "split")',
]) assert.equal(validReport(text,"football"),true,text);
for(const text of [
 'root = Report([FootballVerdict(), CutoffCurve()])',
 'root = Report([FootballVerdict(), AdjustmentControl()])',
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), Verdict()])',
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), TierTable(), TierTable()])',
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), Unknown()])',
 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve()], "columns")',
]) assert.equal(validReport(text,"football"),false,text);
assert.equal(validReport(footballProgram,"rates"),false);
assert.equal(validReport(footballProgram,"plans"),false);
assert.equal(validReport(footballProgram),false);
assert.equal(validReport(defaultProgram,"football"),false);
assert.equal(validReport(planProgram,"football"),false);
console.log("12 football report checks passed");
assert.equal(validReport(harness.exports.liveRateProgram,"rates",true),true);
assert.equal(validReport(harness.exports.livePlanProgram,"plans",true),true);
assert.equal(validReport(defaultProgram,"rates",true),false);
assert.equal(validReport('root = Report([Pair([Verdict(), Weighting()]), EvidenceAudit(), Pair([Records(), Exposure()])])',"rates",true),true);
assert.equal(validReport('root = Report([Pair([Verdict(), Weighting(), Records()]), EvidenceAudit()])',"rates",true),false);
assert.equal(validReport('root = Report([Pair([Verdict(), Weighting()]), Weighting(), EvidenceAudit()])',"rates",true),false);
assert.equal(validReport('root = Report([Pair([Verdict(), PlanBudget()]), Weighting(), EvidenceAudit()])',"rates",true),false);
console.log("7 nested OpenUI and evidence checks passed");
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict()]), Records()])'),true);
assert.equal(validReport(harness.exports.livePlanProgram,"plans",true),true);
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict(), Records()]), EvidenceAudit()])',"rates",true),true);
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict(), Records(), Exposure()])])'),false);
assert.equal(validReport('root = Report([Focus(Weighting(), []), Verdict()])'),false);
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict(), Verdict()])])'),false);
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict(), EvidenceAudit()])])',"rates",true),false);
assert.equal(validReport('root = Report([Focus(Weighting(), [Verdict()])], "split")'),false);
assert.equal(validReport('root = Report([Focus(CostCurve(), [Verdict(), Weighting()])])'),false);
console.log("9 focus layout checks passed");
