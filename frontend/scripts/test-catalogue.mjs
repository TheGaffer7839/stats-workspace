import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import ts from "typescript";
const req=createRequire(import.meta.url);
function load(file){
  const wrapper={exports:{}};
  const require=name=>name==="@/lib/api"?{API_BASE_URL:""}:req(name);
  new Function("require","exports","module",ts.transpileModule(readFileSync(new URL("../src/"+file,import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(require,wrapper.exports,wrapper);
  return wrapper.exports;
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

// An actual WHATWG Response has a one-use body stream. This covers the
// homepage, source proposal, dataset fetch and follow-up requests, not just
// the calculation functions.
const {catalogue}=load("lib/catalogue.ts");
const seen=[];
globalThis.fetch=async(url,init)=>{
  seen.push([url,init]);
  if(url==="/catalogue")return Response.json({entries:[{id:"football-pl-2015-16"}]});
  if(url==="/catalogue/suggest")return Response.json({proposal:{entry_id:"football-pl-2015-16"},entries:[]});
  if(url==="/catalogue/fetch")return Response.json({dataset_id:"dataset-1",analysis:grid});
  if(url==="/catalogue/analyze")return Response.json(grid);
  throw Error("Unexpected route");
};
assert.deepEqual(await catalogue.entries(),[{id:"football-pl-2015-16"}]);
assert.equal((await catalogue.suggest("Does possession win?")).proposal.entry_id,"football-pl-2015-16");
assert.equal((await catalogue.fetch("weather-open-meteo",{},null,"precipitation_sum")).dataset_id,"dataset-1");
assert.deepEqual(JSON.parse(seen.at(-1)[1].body),{entry_id:"weather-open-meteo",params:{},session_id:null,numeric:"precipitation_sum"});
assert.deepEqual(await catalogue.analyze({dataset_id:"dataset-1",numeric:"x"}),grid);
globalThis.fetch=async()=>Response.json({detail:"No matching rows"},{status:422});
await assert.rejects(catalogue.entries(),/No matching rows/);
globalThis.fetch=async()=>Response.json({detail:[{msg:"Missing location"}]},{status:422});
await assert.rejects(catalogue.entries(),/Missing location/);
globalThis.fetch=async()=>new Response("upstream error",{status:502});
await assert.rejects(catalogue.entries(),/Request failed \(502\)/);
console.log("PASS catalogue HTTP success/error bodies are consumed exactly once");

// Pinned entries and old cached snapshots may omit the source link.
const {sourceEndpoint}=load("lib/catalogue.ts");
assert.equal(sourceEndpoint(undefined),null);
assert.equal(sourceEndpoint(""),null);
assert.equal(sourceEndpoint("javascript:alert(1)"),null);
assert.equal(sourceEndpoint("https://github.com/hudl/open-data/tree/4b73468").label,"github.com");
console.log("PASS pinned and older provenance records have safe optional links");

const {fmtCutoff,columnLabel}=load("lib/catalogue.ts");
const narrow={...grid,step:0.00003,points:[1.01231,1.01234,1.01237].map((t,i)=>({...points[i],t}))};
assert.equal(new Set(narrow.points.map(p=>fmtCutoff(narrow,p.t))).size,3);
assert.equal(columnLabel("temperature_2m_max"),"Daily high temperature");
assert.equal(columnLabel("conversion_rate"),"conversion rate");
assert.equal(verdictAt(tied,.31,.81).title,"Disappears");
const nearTie={...grid,points:points.map((p,i)=>({...p,above:{...p.above,rate:i===1?.499:p.above.rate}}))};
assert.equal(verdictAt(nearTie,.31,.81).kind,"disappears");
console.log("PASS narrow sampled ranges and near-tie classification");
