import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
const harness={exports:{}};
new Function("exports","module",ts.transpileModule(readFileSync(new URL("../src/app/plan-math.ts", import.meta.url),"utf8"),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText)(harness.exports, harness);
const {optimize,firstLongTermSwitch,fixedCost}=harness.exports;
const plans=[{months:1,cents:399},{months:3,cents:799},{months:12,cents:1999}];
assert.deepEqual(optimize(plans,6),{cents:1598,covered:6,counts:[0,2,0]});
assert.deepEqual(optimize(plans,7),{cents:1997,covered:7,counts:[1,2,0]});
assert.deepEqual(optimize(plans,8),{cents:1999,covered:12,counts:[0,0,1]});
assert.equal(firstLongTermSwitch(plans),8);
assert.equal(fixedCost(plans[0],8),3192);
assert.equal(firstLongTermSwitch([{months:1,cents:100},{months:2,cents:300}]),null);
assert.throws(()=>optimize(plans,0));
// Independent exhaustive check across all supported horizons.
for(let m=1;m<=24;m++){
 let best=Infinity;
 for(let a=0;a<=24;a++)for(let b=0;b<=8;b++)for(let c=0;c<=2;c++)
   if(a+3*b+12*c>=m)best=Math.min(best,a*399+b*799+c*1999);
 assert.equal(optimize(plans,m).cents,best);
}
console.log("31 subscription calculation checks passed");
const {longestTermCeiling}=harness.exports;
const short=plans.slice(0,2);
for(let m=1;m<=24;m++){
  const threshold=longestTermCeiling(plans,m);
  assert.ok(threshold>0);
  const withPrice=p=>optimize([...short,{months:12,cents:p}],m).cents;
  assert.ok(withPrice(threshold)<optimize(short,m).cents);
  assert.equal(withPrice(threshold+1),optimize(short,m).cents);
}
assert.equal(longestTermCeiling(plans,6),1597);
assert.equal(longestTermCeiling(plans,8),2395);
assert.equal(longestTermCeiling([],6),null);
console.log("75 exact hypothetical price-breakpoint checks passed");
