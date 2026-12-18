export type Goal="price"|"features"|"";
export type LookupInput={subjects:[string,string];goal:Goal;market:string};
type SearchSource={url:string;title?:string;snippet?:string};
type Passage={quote:string};
export type LookupResult={subject:string;state:"found"|"missing"|"unavailable";url?:string;quote?:string};
type Access={
 search:(q:string)=>Promise<{search_id:string;sources:SearchSource[]}>;
 read:(id:string,index:number)=>Promise<{url:string;passages:Passage[]}>;
};

export const vagueComparison=(q:string)=>/^(?:which (?:one|option)|what) (?:is|would be) (?:better|best|cheaper)(?:\s+for me)?[\s?.!]*$/i.test(q.trim());
const priceIntent=/\b(?:price|pricing|cost|cheaper|expensive|billing|annual fee|monthly fee)\b/i;
export function parseComparisonQuestion(question:string):LookupInput|null{
 let q=question.trim().replace(/[?.!]+$/,"");
 const goal:Goal=priceIntent.test(q)?"price":/\b(?:features?|specs?|differences?|capabilities)\b/i.test(q)?"features":"";
 let market="";
 if(goal==="price"){
  const match=q.match(/\s+(?:in|for)\s+([\p{L}][\p{L} .'-]{1,45})$/u);
  if(match&&!/^(?:price|cost|value|features|a month|a year|me)$/i.test(match[1])){
   market=match[1].trim();q=q.slice(0,match.index);
  }
 }
 const sides=q.split(/\s+(?:vs\.?|versus)\s+/i);
 const and=sides.length===1?q.match(/^\s*(?:compare|difference between|between)\s+(.+?)\s+and\s+(.+)$/i):null;
 const pair=and?[and[1],and[2]]:sides;
 if(pair.length!==2)return null;
 const clean=(s:string)=>s.trim().replace(/^(?:compare\s+|what (?:is|are)\s+|which is (?:better|cheaper)[: ,]+)?(?:the\s+)?(?:(?:monthly |annual )?(?:prices?|costs?|features?)\s+(?:of|for)\s+)?/i,"").replace(/(?:[:,]?\s+(?:which is (?:better|cheaper)|(?:monthly |annual )?(?:price|pricing|cost|features?)))$/i,"").trim();
 const [a,b]=pair.map(clean);
 if(!a||!b||a.length>90||b.length>90||a.toLowerCase()===b.toLowerCase())return null;
 return {subjects:[a,b],goal,market};
}

const httpsHost=(url:string)=>{
 try{const u=new URL(url);return u.protocol==="https:"&&!u.username&&!u.password?u.hostname.toLowerCase().replace(/^www\./,""):"";}catch{return "";}
};
const tokens=(s:string)=>s.normalize("NFKC").toLowerCase().match(/[\p{L}\p{N}]+/gu)??[];
function containsSubject(text:string,subject:string){
 const all=new Set(tokens(text)), names=tokens(subject);
 return names.length>0&&names.every(word=>all.has(word));
}
const amount=/(?:₹|£|€|\$|INR\b|USD\b|CAD\b|GBP\b|EUR\b|AUD\b|Rs\.?)\s*\d|\d\s*(?:INR|USD|CAD|GBP|EUR|AUD)\b/i;
const billing=/(?:\/\s*(?:mo(?:nth)?|yr|year|quarter)\b|per (?:month|year|quarter)\b|\b(?:monthly|annually|yearly|every month|every year)\b)/i;
export function lookupReady(input:LookupInput){
 const [a,b]=input.subjects.map(s=>s.trim());
 return !!(a&&b&&a.toLowerCase()!==b.toLowerCase()&&a.length<=90&&b.length<=90&&input.goal&&(input.goal!=="price"||input.market.trim()));
}

export async function lookupComparison(input:LookupInput,access:Access):Promise<LookupResult[]>{
 if(!lookupReady(input))throw Error("Choose what to compare and specify the market for prices.");
 return Promise.all(input.subjects.map(async(raw):Promise<LookupResult>=>{
  const subject=raw.trim();
  try{
   const focus=input.goal==="price"?"plan pricing and billing terms "+input.market.trim():"product features and specifications";
   const result=await access.search(subject+" "+focus+" official provider documentation");
   const index=result.sources.findIndex(s=>httpsHost(s.url)&&containsSubject((s.title??"")+" "+(s.snippet??"")+" "+s.url,subject));
   if(index<0)return {subject,state:"missing"};
   const candidate=result.sources[index];
   const page=await access.read(result.search_id,index);
   // A search result is not proof of provider ownership. Reject an off-host
   // redirect, and only show literal evidence as a candidate, never a verdict.
   if(httpsHost(page.url)!==httpsHost(candidate.url))return {subject,state:"missing"};
   const quote=page.passages.flatMap(p=>p.quote.split(/(?<=[.!?])\s+|\n+/)).find(line=>line.trim().length<=320&&containsSubject(line,subject)&&(input.goal!=="price"||(amount.test(line)&&billing.test(line))));
   return quote?{subject,state:"found",url:page.url,quote:quote.trim()}:{subject,state:"missing",url:page.url};
  }catch{return {subject,state:"unavailable"};}
 }));
}


// Keep measured investigations on the existing catalogue/football paths.
export const measuredComparison = (question:string) =>
 /\b(?:win rate|pass share|possession|correlation|probability|batting average|opponent strength|league table)\b/i.test(question);

export function firstStep(input:LookupInput):"goal"|"market"|"ready"{
 if(!input.goal)return "goal";
 return input.goal==="price"&&!input.market.trim()?"market":"ready";
}
