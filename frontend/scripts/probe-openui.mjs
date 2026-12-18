// One configured OpenUI call with synthetic metadata, no Monid or user data.
// Print only protocol metadata; never print request headers, credentials,
// provider error bodies, or reasoning content.
import {registerHooks} from "node:module";
registerHooks({resolve(name,context,next){
  if(name.startsWith("@/"))return next(new URL("../src/"+name.slice(2)+".ts",import.meta.url).href,context);
  if(/^\.{1,2}\//.test(name)&&context.parentURL?.endsWith(".ts")&&!/\.tsx?$/.test(name))return next(name+".ts",context);
  return next(name,context);
}});
if(!process.env.THESYS_API_KEY){console.log("No configured gateway key found.");process.exit(1);}
const {POST}=await import("../src/app/api/investigation/route.ts");
const {validReport}=await import("../src/app/investigation-spec.ts");
const fetchOriginal=globalThis.fetch;
let observed=Promise.resolve();
globalThis.fetch=async(url,options)=>{
  const response=await fetchOriginal(url,options);
  const copy=response.clone();
  observed=copy.text().then(body=>{
    const counts={events:0,contentChars:0,reasoningChars:0,errors:0,malformed:0,done:false};
    const deltaKeys=new Set(),eventKeys=new Set(),finishReasons=new Set();
    for(const line of body.split(/\r?\n/)){
      if(!line.startsWith("data:"))continue;
      const payload=line.slice(5).trim();
      if(payload==="[DONE]"){counts.done=true;continue;}
      if(!payload)continue;
      try{
        const event=JSON.parse(payload);counts.events++;
        Object.keys(event).forEach(key=>eventKeys.add(key));
        if(event.error)counts.errors++;
        const choice=event.choices?.[0];const delta=choice?.delta??{};
        Object.keys(delta).forEach(key=>deltaKeys.add(key));
        if(typeof delta.content==="string")counts.contentChars+=delta.content.length;
        for(const key of ["reasoning","reasoning_content"])if(typeof delta[key]==="string")counts.reasoningChars+=delta[key].length;
        if(typeof choice?.finish_reason==="string")finishReasons.add(choice.finish_reason);
      }catch{counts.malformed++;}
    }
    console.log(JSON.stringify({upstreamStatus:response.status,contentType:response.headers.get("content-type"),responseChars:body.length,...counts,deltaKeys:[...deltaKeys],eventKeys:[...eventKeys],finishReasons:[...finishReasons]},null,2));
  }).catch(()=>console.log("Could not complete gateway stream inspection"));
  return response;
};
const response=await POST(new Request("http://localhost/api/investigation",{method:"POST",body:JSON.stringify({kind:"plans",claim:"When is Nintendo Switch Online annual cheaper?",live:true,sources:3,periods:3,segment:"Term",metric:"Price"})}));
try{
  const result=await response.text();
  console.log(JSON.stringify({routeStatus:response.status,validLayout:response.ok&&validReport(result,"plans",true),layoutChars:response.ok?result.length:0},null,2));
}catch{console.log("Route stream interrupted");}
await observed;
