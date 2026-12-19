import assert from "node:assert/strict";
import {checkSponsors,validateReceipt,origin} from "./sponsor-smoke.mjs";
import {answerFallback} from "../src/app/brain/answer-spec.ts";
const receipt=(endpoint,run_id)=>({provider:"tinyfish",endpoint,run_id,
  price:{type:"PER_CALL",amount:{value:0,currency:"USD"}},
  reported_cost:{value:0,currency:"USD"},
  selection:{inspected_price:{amount:{value:0,currency:"USD"}},considered:[]}});
const search=receipt("/free/search","01MA4P4Z1TG8N16HZM2FMS11F5");
const read=receipt("/free/fetch","01MA4PY22YYTV6JQEFQM2CVME6");
assert.equal(validateReceipt(search,"/free/search").cost,0);
for(const invalid of [{...search,run_id:null},{...search,reported_cost:{value:0.001,currency:"USD"}},
  {...search,selection:null},{...search,provider:"other"}]) assert.throws(()=>validateReceipt(invalid,"/free/search"));
assert.throws(()=>origin("https://example.org/private"));
assert.throws(()=>origin("http://example.org"));
const json=data=>new Response(JSON.stringify(data));
const fake=async(url,options)=>{
  const body=JSON.parse(options.body);
  if(url.endsWith("/api/investigation"))return new Response(answerFallback(body.answerShape));
  if(url.endsWith("/evidence/discover"))return json({status:"sources",search_id:"test",sources:[{url:"https://en.wikipedia.org/wiki/Breaking_Bad"}],receipt:search});
  assert.equal(body.index,0);
  return json({url:"https://en.wikipedia.org/wiki/Breaking_Bad",passages:[{quote:"The series has a total of 62 episodes.",quantities:["62"]}],receipt:read});
};
assert.equal((await checkSponsors("http://127.0.0.1:3100",fake,()=>{})).failed,0);
const failure=async(url,options)=>url.endsWith("/api/investigation")?new Response("invalid"):fake(url,options);
assert.equal((await checkSponsors("http://127.0.0.1:3100",failure,()=>{})).failed,2);
console.log("PASS sponsor gate validates both layouts, receipts, source passage and failure behavior without external calls");
