import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import ts from "typescript";
const req=createRequire(import.meta.url);
function load(file){
  const module={exports:{}};
  const require=name=>name==="@/lib/api"?{API_BASE_URL:""}:req(name);
  new Function("require","exports","module",ts.transpileModule(readFileSync(new URL("../src/"+file,import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(require,module.exports,module);
  return module.exports;
}
const {thresholdView,crossingBracket,verdictAt}=load("lib/catalogue.ts");
const points=[0.31,0.81,1.31,1.81].map((t,i)=>({
  t,share_above:(8-i)/10,share_below:(2+i)/10,
  above:{n:8-i,rate:[.8,.65,.6,.3][i],ci:[.1,.9]},
  below:{n:2+i,rate:.5,ci:[.1,.9]},
}));
const grid={min:.31,max:1.81,step:.5,n:10,numeric:"x",group:null,outcome:"won",crossing_weight:.2,points};
for(const p of points){
 const view=thresholdView(grid,p.t);
 assert.equal(view.t,p.t);
 assert.equal(view.above.n,p.above.n);
 assert.equal(view.above.rate,p.above.rate);
}
const b=crossingBracket(grid);
assert.equal(b.before,1.31);assert.equal(b.after,1.81);
assert.ok(Math.abs(b.estimated-(1.31+1/6))<1e-12);
assert.equal(thresholdView(grid,b.after).leader,"below");
assert.equal(verdictAt(grid,points[0].t,b.after).kind,"reverses");
assert.equal(thresholdView(grid,1.4).t,1.31);
const tied={...grid,points:points.map((p,i)=>({...p,above:{...p.above,rate:i===1?.5:p.above.rate}}))};
assert.equal(verdictAt(tied,.31,.81).kind,"disappears");
const {validSourceReport,sourceFallback}=load("app/source-spec.ts");
for(const outcome of [true,false])for(const group of [true,false]){
 assert.equal(validSourceReport(sourceFallback(outcome,group),group),true);
}
for(const text of ['root = SourceReport([Answer()], "stack")','root = SourceReport([Answer(), Cutoff(), Answer()], "stack")','root = SourceReport([Answer(), Cutoff(), Groups()], "stack")','root = SourceReport([Answer(), Cutoff()], "fake")','root = SourceReport([Fake(), Cutoff()], "stack")']){
 assert.equal(validSourceReport(text,false),false,text);
}
assert.equal(validSourceReport('root = SourceReport([Cutoff(), Groups(), Answer()], "chart-first")',true),true);
console.log("Catalogue sample, reversal bracket, and OpenUI composition checks passed");
