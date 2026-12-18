import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import ts from "typescript";
const require=createRequire(import.meta.url);
function load(file){
 const m={exports:{}};
 new Function("require","exports","module",ts.transpileModule(readFileSync(new URL("../src/app/decision/"+file,import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(require,m.exports,m);
 return m.exports;
}
const {calculate,compatible}=load("math.ts");
const data={upfront:6000,outside:400,own:100,maintenance:0,uses:10,months:2};
assert.equal(calculate(data).leader,"tie");
assert.equal(calculate(data).firstWin,3);
assert.equal(calculate(data).minimumUses,11);
assert.equal(calculate({...data,uses:0}).firstWin,null);
assert.equal(calculate({...data,outside:100}).minimumUses,null);
assert.throws(()=>calculate({...data,months:37}));
for(let months=1;months<=36;months++){
 for(let uses=0;uses<=120;uses++){
  const input={...data,uses,months,maintenance:200};
  const r=calculate(input);
  assert.equal(r.gap,months*uses*400-(6000+months*(uses*100+200)));
  const minimum=r.minimumUses;
  assert.ok(calculate({...input,uses:minimum}).gap>0);
  assert.ok(calculate({...input,uses:minimum-1}).gap<=0);
 }
}
assert.equal(compatible({cents:500,currency:"DOLLAR_UNSPECIFIED"},"us"),true);
assert.equal(compatible({cents:500,currency:"DOLLAR_UNSPECIFIED"},"in"),false);
const {decisionFallback,validDecision}=load("spec.ts");
assert.equal(validDecision(decisionFallback),true);
assert.equal(validDecision("root = Decision([Sources(), Outcome(), CostLines(), Assumptions()])"),true);
for(const p of ["root = Decision([Outcome(), Assumptions(), Sources()])","root = Decision([Outcome(), Assumptions(), CostLines(), Sources(), Outcome()])","root = Decision([Pair([Outcome()]), Assumptions(), CostLines(), Sources()])","root = Decision([Outcome(), Assumptions(), CostLines(), Sources(), Fake()])"])assert.equal(validDecision(p),false,p);
console.log("4,356 ownership scenarios and OpenUI spec checks passed");
const {scenarioGrid}=load("math.ts");
for (const input of [data,{...data,uses:17,months:11},{...data,uses:120,months:36},{...data,outside:0,own:100}]){
 const grid=scenarioGrid(input);
 assert.ok(grid.months.includes(input.months));
 assert.ok(grid.rows.some(row=>row.uses===input.uses));
 assert.equal(new Set(grid.months).size,grid.months.length);
 for(const row of grid.rows)for(const cell of row.cells){
  assert.deepEqual({...cell,months:undefined},{...calculate({...input,uses:row.uses,months:cell.months}),months:undefined});
 }
}
assert.equal(validDecision("root = Decision([Outcome(), Assumptions(), CostLines(), ScenarioMap(), Sources()])"),true);
assert.equal(validDecision("root = Decision([Outcome(), Assumptions(), CostLines(), ScenarioMap(), ScenarioMap(), Sources()])"),false);
console.log("Scenario map grid and OpenUI validation checks passed");
