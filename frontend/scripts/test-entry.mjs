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
