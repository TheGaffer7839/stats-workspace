import assert from "node:assert/strict";
import {readFileSync,existsSync} from "node:fs";
import {createRequire} from "node:module";
import {fileURLToPath} from "node:url";
import path from "node:path";
import ts from "typescript";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
const req=createRequire(import.meta.url);
const root=fileURLToPath(new URL("../src",import.meta.url));
const cache=new Map();
function load(file){
  const abs=path.resolve(root,file);
  if(cache.has(abs))return cache.get(abs).exports;
  const wrapper={exports:{}};
  cache.set(abs,wrapper);
  function require(name){
    if(name.endsWith(".css"))return new Proxy({}, {get:(_o,k)=>k==="__esModule"?false:String(k)});
    if(name==="@/lib/api")return {API_BASE_URL:"/api/backend"};
    if(name.startsWith("@/")||name.startsWith(".")){
      const base=name.startsWith("@/")?path.join(root,name.slice(2)):path.resolve(path.dirname(abs),name);
      const resolved=[base,base+".ts",base+".tsx"].find(p=>existsSync(p));
      if(!resolved)throw Error("Missing "+name);
      return load(resolved);
    }
    return req(name);
  }
  new Function("require","exports","module",ts.transpileModule(readFileSync(abs,"utf8"),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true},
  }).outputText)(require,wrapper.exports,wrapper);
  return wrapper.exports;
}
const {Provenance}=load("app/SourcePage.tsx");
const {SourceWorkbench}=load("app/SourceWorkbench.tsx");
const grid={min:40,max:41,step:.5,n:10,numeric:"share",group:"opponent_tier",outcome:"won",crossing_weight:.5,points:[40,40.5,41].map((t,i)=>({t,share_above:(8-i)/10,share_below:(2+i)/10,above:{n:8-i,rate:.6-i*.1,ci:[0.2,.9]},below:{n:2+i,rate:.5,ci:[.1,.9]},groups:[{label:"Top 6",n:4,share_above:.5,rate_above:.5}]}))};
const entry={id:"football-pl-2015-16",name:"Premier League",kind:"pinned",schema:[{name:"share",kind:"quantity"},{name:"opponent_tier",kind:"category"}],provenance:{publisher:"StatsBomb",snapshot:"Pinned commit",refresh:"Never",license:"Open data"}};
const snap={entry,origin:"catalogue",dataset_id:"test-1",profile:{n:10},analysis:grid,units:{share:"percent"},question:"Does possession win?"};
for (const provenance of [entry.provenance,{...entry.provenance,url:"https://github.com/hudl/open-data"}]) {
  const html=renderToStaticMarkup(React.createElement(Provenance,{snap:{...snap,entry:{...entry,provenance}}}));
  assert.match(html,/StatsBomb/);assert.match(html,/Pinned commit/);
  assert.equal(html.includes("github.com"),Boolean(provenance.url));
}
const markup=renderToStaticMarkup(React.createElement(SourceWorkbench,{snap,grid}));
assert.match(markup,/Explore the same data/);
assert.match(markup,/Top 6/);
assert.match(markup,/Move the cutoff|Threshold control/);
console.log("PASS actual source workbench and pinned provenance render with React");
const crossingGrid={...grid,points:grid.points.map((p,i)=>({...p,above:{...p.above,rate:[.6,.55,.4][i]}}))};
const reversalMarkup=renderToStaticMarkup(React.createElement(SourceWorkbench,{snap,grid:crossingGrid}));
assert.match(reversalMarkup,/Inspect the reversal/);
assert.match(reversalMarkup,/Before ·/);
assert.match(reversalMarkup,/After ·/);
assert.match(reversalMarkup,/Completed-pass share/);
assert.ok(reversalMarkup.indexOf("Current answer")<reversalMarkup.indexOf("Explore the same data"));
console.log("PASS result-first rendering and both calculated reversal controls");
const {default:EntityComparison}=load("app/EntityComparison.tsx");
const entityMarkup=renderToStaticMarkup(React.createElement(EntityComparison,{data:{
  entity_header:"Platform",fields:["Premium Plan","Max Screens"],selected:[0,1],
  options:[
    {label:"Disney+ Hotstar",values:[{raw:"₹499/mo",billing:{currency:"INR",monthly:"499.00",months:1,minor_numerator:49900,minor_denominator:1}},{raw:"4",billing:null}]},
    {label:"Amazon Prime",values:[{raw:"₹1,499/yr",billing:{currency:"INR",monthly:"124.92",months:12,minor_numerator:37475,minor_denominator:3}},{raw:"3",billing:null}]},
  ],
}}));
assert.match(entityMarkup,/Side-by-side attributes/);
assert.match(entityMarkup,/Amazon Prime has the lower effective monthly price/);
assert.match(entityMarkup,/124.92/);
assert.doesNotMatch(entityMarkup,/chi.square|p-value/i);
console.log("PASS named entity OpenUI comparison and explicit billing equivalents");
