import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import ts from "typescript";
function load(file){
 const m={exports:{}};
 new Function("exports","module",ts.transpileModule(readFileSync(new URL("../src/app/"+file,import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(m.exports,m);
 return m.exports;
}
const {readEntry,entryHref}=load("entry-routing.ts");
assert.equal(readEntry("").kind,"football");
assert.equal(readEntry("?case=subscriptions").kind,"subscriptions");
assert.equal(readEntry("?case=baseball").kind,"baseball");
assert.equal(readEntry("?case=airline").kind,"airline");
assert.deepEqual(readEntry("?q="+encodeURIComponent("A & B?")),{kind:"question",question:"A & B?"});
assert.equal(readEntry("?q=a").kind,"football");
assert.equal(entryHref("ownership"," Coffee maker "),"/decision?product=Coffee%20maker");
assert.equal(entryHref("comparison","A & B?"),"/investigate?q=A%20%26%20B%3F");
const {createQuota}=load("api/demo-limit.ts");
let now=0;const available=createQuota(2,60,()=>now);
assert.ok(available());assert.ok(available());assert.ok(!available());now=60;assert.ok(available());
console.log("Entry routing and demo quota checks passed");
const {currencyClarification,classifyQuestion}=load("entry-routing.ts");
assert.equal(classifyQuestion("which is better between Chinese euro and American dollar right now to buy"),"rates");
assert.equal(currencyClarification("which is better between Chinese euro and American dollar right now to buy").options.length,2);
assert.equal(currencyClarification("Chinese yuan vs American dollar"),null);
assert.equal(classifyQuestion("which is better between Chinese yuan and American dollar right now to buy"),"rates");
assert.equal(classifyQuestion("Should I buy a coffee maker or keep paying daily?"),"ownership");
console.log("PASS explicit currency clarification and routing");

assert.equal(classifyQuestion("Which is more efficient, Claude Premium subscription or 3 Gemini Pro subscriptions?"),"rates");
