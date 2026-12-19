// Exercise the real route using an offline SSE provider. No credentials,
// actual gateway calls, provider credits or database rows are involved.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
registerHooks({
  resolve(name, context, next) {
    if (name.startsWith("@/")) return next(new URL("../src/"+name.slice(2)+".ts",import.meta.url).href,context);
    if (/^\.{1,2}\//.test(name) && context.parentURL?.endsWith(".ts") && !/\.tsx?$/.test(name)) return next(name+".ts",context);
    return next(name,context);
  },
});
const {POST}=await import("../src/app/api/investigation/route.ts");
const {validSourceReport}=await import("../src/app/source-spec.ts");
const {requestedMeasure,classifyQuestion}=await import("../src/app/entry-routing.ts");

process.env.THESYS_API_KEY="offline-test";
process.env.OPENUI_BASE_URL="https://test.invalid/v1";
const original={claim:"How often did rainfall cross the cutoff?",kind:"source",outcome:false,group:true,metric:"precipitation_sum",segment:"month"};
const marker="PRIVATE-OBSERVATION-84732";
const program='root = SourceReport([Cutoff(), Groups(), Answer()], "chart-first")';
let calls=0;
globalThis.fetch=async(url,{body,redirect})=>{
  calls++;
  assert.equal(url,"https://test.invalid/v1/chat/completions");
  assert.equal(redirect,"error");
  const req=JSON.parse(body);
  assert.ok(req.stream);
  assert.match(req.messages[0].content,/SourceReport/);
  assert.match(req.messages[0].content,/Groups/);
  assert.deepEqual(JSON.parse(req.messages[1].content),original);
  assert.ok(!body.includes(marker));
  const event=content=>"data: "+JSON.stringify({choices:[{delta:{content}}]})+"\n\n";
  return new Response(event(program.slice(0,16))+event(program.slice(16))+"data: [DONE]\n\n");
};
const post=body=>POST(new Request("http://localhost/api/investigation",{method:"POST",body:JSON.stringify(body)}));
const result=await post({...original,rows:[marker],statistics:{values:[marker]}});
assert.equal(result.status,200);
assert.equal(await result.text(),program);
assert.equal(validSourceReport(program,true),true);
assert.equal((await post({...original,metric:{values:[marker]}})).status,400);
assert.equal(calls,1);
globalThis.fetch=async()=>new Response("hidden provider data",{status:429});
assert.equal((await post(original)).status,502);
delete process.env.THESYS_API_KEY;
assert.equal((await post(original)).status,503);
assert.equal(requestedMeasure("weather-open-meteo","Rainfall in Chennai"),"precipitation_sum");
assert.equal(requestedMeasure("weather-open-meteo","Hottest days in 2025"),"temperature_2m_max");
assert.equal(requestedMeasure("football-pl-2015-16","Rainfall"),undefined);
assert.equal(classifyQuestion("When does an annual subscription beat monthly?"),"plans");
assert.equal(classifyQuestion("Is buying a coffee maker cheaper than ordering daily?"),"ownership");
console.log("PASS source generation route, metadata isolation, provider errors, and direct question routing");

process.env.THESYS_API_KEY="offline-test";
const {validReport,livePlanProgram}=await import("../src/app/investigation-spec.ts");
const planRequest={kind:"plans",claim:"When is monthly cheaper than annual?",live:true};
globalThis.fetch=async(_url,{body})=>{
  const system=JSON.parse(body).messages[0].content;
  assert.match(system,/PlanVerdict/);
  assert.match(system,/EvidenceAudit/);
  assert.doesNotMatch(system,/FootballVerdict|OpponentMix|SeasonBars/);
  return new Response("data: "+JSON.stringify({choices:[{delta:{content:livePlanProgram}}]})+"\n\ndata: [DONE]\n\n");
};
const planResponse=await post(planRequest);
assert.equal(planResponse.status,200);
assert.equal(validReport(await planResponse.text(),"plans",true),true);
console.log("PASS plan-only OpenUI generation spec excludes unrelated instruments");

// A 200 from the gateway isn't a successful generation if it has no visible text.
const sse = (obj)=>"data: "+JSON.stringify(obj)+"\n\n";
globalThis.fetch=async()=>new Response(sse({choices:[{delta:{reasoning_content:"not for the renderer"}}]})+sse({choices:[{delta:{},finish_reason:"stop"}]})+"data: [DONE]\n\n");
const empty=await post(planRequest);
assert.equal(empty.status,502);
assert.equal((await empty.json()).error,"Gateway returned no OpenUI content");
globalThis.fetch=async()=>new Response(sse({error:{message:"provider private diagnostic"}}));
const upstreamError=await post(planRequest);
assert.equal(upstreamError.status,502);
assert.equal((await upstreamError.json()).error,"Gateway stream failed");
globalThis.fetch=async()=>new Response(new ReadableStream({start(controller){
  const result=sse({choices:[{delta:{content:livePlanProgram}}]}).trimEnd();
  const bytes=new TextEncoder().encode(result);
  controller.enqueue(bytes.slice(0,25));controller.enqueue(bytes.slice(25));controller.close();
}}));
assert.equal(await (await post(planRequest)).text(),livePlanProgram);
console.log("PASS empty, error and fragmented gateway streams");
const {validEntityReport}=await import("../src/app/entity-spec.ts");
const entityProgram="root = EntityReport([ComparisonMatrix(), PickEntities(), AttributeFocus()])";
globalThis.fetch=async(_url,{body})=>{
  const messages=JSON.parse(body).messages;
  assert.match(messages[0].content,/EntityReport/);
  assert.doesNotMatch(messages[0].content,/FootballVerdict|PlanVerdict|Cutoff\(/);
  assert.ok(!body.includes(marker));
  return new Response(sse({choices:[{delta:{content:entityProgram}}]})+"data: [DONE]\n\n");
};
const entityResponse=await post({claim:"Hotstar vs Prime Video",kind:"entity",rows:[marker]});
assert.equal(entityResponse.status,200);
assert.equal(validEntityReport(await entityResponse.text()),true);
assert.equal(validEntityReport("root = EntityReport([PickEntities(), PickEntities(), ComparisonMatrix()])"),false);
assert.equal(validEntityReport("root = EntityReport([ComparisonMatrix(), PickEntities()])"),false);
console.log("PASS entity-only generated layout validation and data isolation");

process.env.OPENUI_DISABLE_THINKING="1";
process.env.OPENUI_MODEL="deepseek-ai/DeepSeek-V4.1-Flash-1017";
globalThis.fetch=async(_url,{body})=>{
  const request=JSON.parse(body);
  assert.equal(request.model,"deepseek-ai/DeepSeek-V4.1-Flash-1017");
  assert.equal(request.reasoning_effort,"none");
  assert.equal(request.max_tokens,1000);
  return new Response(sse({choices:[{delta:{content:entityProgram}}]})+"data: [DONE]\n\n");
};
assert.equal(await (await post({claim:"Compare two platforms",kind:"entity"})).text(),entityProgram);
delete process.env.OPENUI_DISABLE_THINKING;
console.log("PASS bounded fast Nebius-compatible generation");
const {validAnswerReport}=await import("../src/app/brain/answer-spec.ts");
const answerShape={chart:true,table:false,evidence:true,caveats:true};
const answerProgram="root = AnswerReport([Headline(), Evidence(), Visualization(), Limitations()])";
globalThis.fetch=async(_url,{body})=>{
  const messages=JSON.parse(body).messages;
  assert.match(messages[0].content,/AnswerReport/);
  assert.doesNotMatch(messages[0].content,/FootballVerdict|PlanVerdict/);
  assert.ok(!body.includes(marker));
  assert.deepEqual(JSON.parse(messages[1].content).answerShape,answerShape);
  return new Response(sse({choices:[{delta:{content:answerProgram}}]})+"data: [DONE]\n\n");
};
const answerResponse=await post({claim:"Compare observations",kind:"answer",answerShape,rows:[marker]});
assert.equal(answerResponse.status,200);
assert.equal(validAnswerReport(await answerResponse.text(),answerShape),true);
assert.equal((await post({claim:"Compare observations",kind:"answer"})).status,400);
console.log("PASS answer composition uses only layout metadata and rejects missing shape");

process.env.BREAKPOINT_PUBLIC_DEMO="1";
process.env.BREAKPOINT_COMPOSE_HOURLY="10";
let streamedCalls=0;
globalThis.fetch=async()=>{
  streamedCalls++;
  return new Response(sse({choices:[{delta:{content:entityProgram}}]})+"data: [DONE]\n\n");
};
const streamPost=(chunks,headers={})=>POST(new Request("http://localhost/api/investigation",{
  method:"POST",headers,duplex:"half",body:new ReadableStream({start(c){
    for(const chunk of chunks)c.enqueue(new TextEncoder().encode(chunk));
    c.close();
  }})
}));
assert.equal((await streamPost(['{"claim":"Compare',' platforms","kind":"entity"}'])).status,200);
assert.equal((await streamPost(["x".repeat(5000),"x".repeat(5000)])).status,413);
assert.equal((await streamPost(["x".repeat(9000)],{"content-length":"1"})).status,413);
assert.equal(streamedCalls,1);
console.log("PASS streamed public body caps before provider call");
