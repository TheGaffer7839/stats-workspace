import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import ts from "typescript";
const harness={exports:{}};
new Function("exports","module",ts.transpileModule(readFileSync(new URL("../src/app/source-discovery.ts",import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(harness.exports, harness);
const {discoveryQuery,rankSources,inspectCandidates,previewTable}=harness.exports;
const q="When is a Nintendo Switch Online annual membership cheaper than monthly in the United States?";
assert.match(discoveryQuery(q),/Nintendo Switch Online United States official support/);
assert.equal(discoveryQuery("Derek Jeter vs David Justice batting average"),"Derek Jeter vs David Justice batting average");
const sources=[{url:"https://blog.example.com/prices",title:"Nintendo Switch Online membership prices"},{url:"https://support.example.com/pricing",title:"Nintendo Switch Online membership pricing"},{url:"https://support.example.com/pricing?utm_source=test",title:"Duplicate"},{url:"https://example.com/prices.pdf",title:"PDF"}];
const ranked=rankSources(q,sources);
assert.equal(ranked.length,2);
assert.equal(ranked[0].url,sources[1].url);
const plan={region:"United States",tier:"Individual",currency:"USD",plans:[{months:1,cents:399},{months:12,cents:1999}]};
const result=inspectCandidates(q,ranked,[{url:ranked[0].url,title:"Official prices",tables:[{rows:[["Plan","Price"]],plans:[plan]}],truncated:false}]);
assert.equal(result.candidates.length,1);
assert.equal(result.candidates[0].match,"Requested market matches");
assert.deepEqual(result.checks.map(x=>x.status),["matched","unreadable"]);
assert.equal(inspectCandidates(q,ranked,[{url:ranked[0].url,tables:[{rows:[],plans:[plan]}],truncated:true}]).candidates.length,0);
console.log("8 source discovery checks passed");

// The same plan table repeated on several sources or twice on one page yields one candidate.
const terms=[{months:1,cents:399},{months:3,cents:799},{months:12,cents:1999}];
const usPlan={region:"United States",tier:"Individual",currency:"USD",plans:terms};
const dupSources=[
  {url:"https://support.example.com/a",title:"Nintendo Switch Online membership pricing",snippet:"United States plans"},
  {url:"https://support.example.com/b",title:"Pricing",snippet:""},
];
const dupDocs=[
  {url:dupSources[0].url,title:dupSources[0].title,tables:[{rows:[["Plan","Price"]],plans:[usPlan]},{rows:[["Plan","Price"]],plans:[usPlan]}],truncated:false},
  {url:dupSources[1].url,title:dupSources[1].title,tables:[{rows:[["Plan","Price"]],plans:[usPlan]}],truncated:false},
];
const deduped=inspectCandidates(q,dupSources,dupDocs);
assert.equal(deduped.candidates.length,1);
assert.equal(deduped.candidates[0].url,dupSources[0].url);
assert.equal(deduped.checks[0].detail,"1 compatible comparison");
assert.equal(deduped.checks[1].detail,"1 compatible comparison");
console.log("3 duplicate candidate checks passed");

// A repeated comparison across sources keeps the higher-scoring copy.
const rateSources=[
  {url:"https://data.example.com/rates",title:"Batting average table",snippet:""},
  {url:"https://data.example.com/rates-rich",title:"Batting average table",snippet:"Derek Jeter David Justice batting average by year"},
];
const comparison={metric:"Batting average",segment_label:"Year",groups:["Derek Jeter","David Justice"],periods:[{label:"1995",counts:[[12,48],[11,41]]}],pooled:[12/48,11/41],equal:[(12/48+11/41)/2,(12/48+11/41)/2],crossing:null,totals:[[12,48],[11,41]]};
const rateDocs=[
  {url:rateSources[0].url,title:rateSources[0].title,tables:[{rows:[["Year","Jeter","Justice"]],comparison}],truncated:false},
  {url:rateSources[1].url,title:rateSources[1].title,tables:[{rows:[["Year","Jeter","Justice"]],comparison}],truncated:false},
];
const rateDeduped=inspectCandidates("Derek Jeter vs David Justice batting average",rateSources,rateDocs);
assert.equal(rateDeduped.candidates.length,1);
assert.equal(rateDeduped.candidates[0].url,rateSources[1].url);
assert.equal(rateDeduped.candidates[0].match,"Both group names match the question");
console.log("2 repeated comparison checks passed");

// Unmatched-table preview skips table-less documents.
assert.deepEqual(previewTable([]),[]);
assert.deepEqual(previewTable([
  {url:"https://a.example.com",title:"No tables",tables:[],truncated:false},
  {url:"https://b.example.com",title:"Has a table",tables:[{rows:[["Year","Team A","Team B"],["2020","12","7"]]}],truncated:false},
]),[["Year","Team A","Team B"],["2020","12","7"]]);
console.log("3 unmatched preview checks passed");
assert.equal(deduped.candidates[0].corroborating.length,1);
assert.equal(deduped.candidates[0].corroborating[0].url,dupSources[1].url);
const other={...deduped.candidates[0],url:"https://other.example.com/price",plan:{...usPlan,plans:[...terms.slice(0,2),{months:12,cents:2499}]}};
assert.equal(harness.exports.sourceDifferences(deduped.candidates[0],[other]).length,1);
assert.equal(harness.exports.sourceDifferences(deduped.candidates[0],[{...other,plan:{...other.plan,region:"Canada"}}]).length,0);
assert.equal(harness.exports.sourceDifferences(deduped.candidates[0],[{...other,plan:usPlan}]).length,0);
console.log("5 source agreement checks passed");
