// Exercise the real sponsor-backed routes through the production frontend.
// Off by default: --live is required. At most two OpenUI generations and one
// free Monid search plus one free Monid read; no retry or paid provider route.
import {pathToFileURL} from "node:url";
import {validAnswerReport} from "../src/app/brain/answer-spec.ts";
import {freePrice} from "../src/lib/monidPrice.ts";

const CASES = [
  {claim:"How does my savings balance change over time?", answerShape:{chart:true,table:true,evidence:false,caveats:true}},
  {claim:"What are the published episode counts for two television series?", answerShape:{chart:false,table:true,evidence:true,caveats:false}},
];
export function origin(value) {
  const url = new URL(value);
  if (url.username || url.password || url.pathname !== "/" || url.search || url.hash ||
      !(url.protocol === "https:" || (url.protocol === "http:" && ["127.0.0.1","localhost","[::1]"].includes(url.hostname))))
    throw new Error("Expected bare HTTPS or loopback HTTP origin.");
  return url.origin;
}
function require(condition, message) {if (!condition) throw new Error(message);}
export function validateReceipt(receipt, endpoint) {
  require(receipt?.provider === "tinyfish" && receipt.endpoint === endpoint, "Wrong Monid provider/endpoint");
  require(/^[0-9A-HJKMNP-TV-Z]{26}$/.test(receipt.run_id ?? ""), "Missing Monid run ID");
  require(receipt.reported_cost?.value === 0 && receipt.reported_cost?.currency === "USD", "Missing or nonzero Monid cost");
  require(freePrice(receipt.price), "Unverified execution price: " + JSON.stringify(receipt.price));
  require(freePrice(receipt.selection?.inspected_price), "Missing zero-price inspection: " + JSON.stringify(receipt.selection?.inspected_price));
  require(Array.isArray(receipt.selection?.considered), "Missing tool discovery trace");
  return {run: receipt.run_id, cached: !!receipt.cache_hit, cost: receipt.reported_cost.value};
}
export async function checkSponsors(base, fetcher = fetch, log = console.log, {layoutLimitMs=8000,monidOnly=false}={}) {
  base = origin(base);
  const results = [];
  async function post(path, payload, {timeout=150000,text=false}={}) {
    const started = performance.now();
    const response = await fetcher(base+path, {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(payload),redirect:"error",signal:AbortSignal.timeout(timeout)});
    require(response.ok, path+" returned HTTP "+response.status);
    const data = text ? await response.text() : await response.json();
    return {data, elapsed:performance.now()-started};
  }
  async function check(name, action) {
    try {const detail=await action(); results.push({name,ok:true,...detail}); log("PASS "+name+" "+JSON.stringify(detail));}
    catch(e) {results.push({name,ok:false,error:e instanceof Error?e.message:String(e)});log("FAIL "+name+": "+results.at(-1).error);}
  }
  if (!monidOnly) for (const [i,c] of CASES.entries()) await check("OpenUI shape "+(i+1),async()=>{
    const {data,elapsed}=await post("/api/investigation",{kind:"answer",...c},{text:true,timeout:30000});
    require(data.length<=4000 && validAnswerReport(data,c.answerShape),"Invalid generated OpenUI Lang (fallback does not count)");
    require(elapsed<=layoutLimitMs,"Valid program exceeded browser's composition time budget");
    return {milliseconds:Math.round(elapsed),program:data};
  });
  await check("Monid search → source read",async()=>{
    const question="Breaking Bad television series number of episodes";
    const {data:search,elapsed:searchMs}=await post("/api/backend/evidence/discover",{question,research:true});
    const searchReceipt=validateReceipt(search.receipt,"/free/search");
    require(search.status==="sources" && search.search_id && search.sources?.length,"No source discovery results");
    // Prefer the episode-list Wikipedia article if returned, otherwise inspect the
    // first search result once. This is a transport gate, not a factual score.
    const index=search.sources.findIndex(s=>{
      try {const u=new URL(s.url);return u.hostname==="en.wikipedia.org" && u.pathname==="/wiki/List_of_Breaking_Bad_episodes";}catch{return false;}
    });
    const {data:read,elapsed:readMs}=await post("/api/backend/evidence/read",{search_id:search.search_id,index:Math.max(0,index)});
    const readReceipt=validateReceipt(read.receipt,"/free/fetch");
    require(searchReceipt.run!==readReceipt.run,"Search and fetch reused the same run ID");
    require(read.passages?.some(p=>typeof p.quote==="string" && p.quantities?.some(q=>typeof q==="string" && /\d/.test(q) && p.quote.includes(q))),"No literal source passage with a quantity: "+JSON.stringify({source:read.url,passages:read.passages?.length??0}));
    const url=new URL(read.url);
    require(["https:","http:"].includes(url.protocol) && !url.username && !url.password,"Missing public source URL");
    return {source:url.href,passages:read.passages.length,searchMs:Math.round(searchMs),readMs:Math.round(readMs),searchReceipt,readReceipt};
  });
  const failed=results.filter(r=>!r.ok).length;
  log(`Sponsor gate: ${results.length-failed}/${results.length} passed. Source accuracy and browser interaction still require inspection.`);
  return {results,failed};
}
if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const args=process.argv.slice(2);
  const positional=args.slice(1).filter(a=>a!=="--monid-only");
  if (args[0]!=="--live" || positional.length>1 || args.length>3) {
    console.error("Usage: node scripts/sponsor-smoke.mjs --live [--monid-only] [https://your-origin or http://127.0.0.1:3100]");
    process.exitCode=2;
  } else {
    try {const report=await checkSponsors(positional[0]??"http://127.0.0.1:3100",fetch,console.log,{monidOnly:args.includes("--monid-only")});process.exitCode=report.failed?1:0;}
    catch(e) {console.error(e.message);process.exitCode=1;}
  }
}
