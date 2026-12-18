import type { PlanSet } from "./plan-math";
import type sample from "./sample.json";

export type Comparison = Omit<typeof sample.comparison,"crossing"> & {crossing:number|null;segment_label?:string;metric?:string};
export type Source = {title?:string;url:string;snippet?:string;site_name?:string;date?:string};
export type Candidate = {comparison?:Comparison;plan?:PlanSet;url:string;title?:string;table:number;score:number;match:string;rows:string[][]; corroborating?:{url:string;title?:string;table:number}[]};
export type DocumentResult = Source & {truncated:boolean;tables:{rows:string[][];comparison?:Comparison;plans?:PlanSet[]}[]};
export type SourceCheck = {url:string;status:"matched"|"no-match"|"unreadable";detail:string};
export type FetchError = {url:string;error?:string};

const common=new Set("a an the is are was were what which who how much many when should would can could do does did i me my it at for from to on of in by with vs versus and or than more most better compare comparison cheaper cheapest between cost costs price prices plan plans subscription membership monthly annual yearly quarterly year years month months us usa data table statistics source rate rates".split(" "));
const tokenize=(s:string)=>s.toLowerCase().normalize("NFKD").match(/[a-z0-9]+/g)??[];
const terms=(s:string)=>[...new Set(tokenize(s).filter(t=>t.length>=2&&!common.has(t)))];
const planQuestion=(s:string)=>/\b(subscription|membership|monthly|annual|quarterly|yearly|pricing)\b/i.test(s);
function host(url:string){try{return new URL(url).hostname}catch{return ""}}
function canonical(url:string){try{const u=new URL(url);u.hash="";for(const k of [...u.searchParams.keys()])if(k.startsWith("utm_"))u.searchParams.delete(k);return u.href.replace(/\/$/,"")}catch{return url}}
function coverage(q:string,content:string){const keys=terms(q), words=new Set(tokenize(content));return keys.filter(k=>words.has(k)).length/Math.max(keys.length,1)}
export function candidateKey(candidate:Candidate):string{
  if(candidate.plan)return ["plan",candidate.plan.region,candidate.plan.tier,candidate.plan.currency,...candidate.plan.plans.map(p=>`${p.months}:${p.cents}`)].join("|");
  if(!candidate.comparison)return "";
  const c=candidate.comparison;
  return ["rates",c.metric??"",c.segment_label??"",c.groups.join("~"),c.periods.map(p=>p.label+":"+p.counts.map(pair=>pair.join("/")).join("~")).join("|")].join("|");
}

export function discoveryQuery(claim:string):string{
  if(planQuestion(claim)){
    const query=claim.replace(/\b(when|what|which|how|is|are|a|an|the|should|i|buy|pay|cheaper|cheapest|better|than|versus|vs|or|and|in|for|monthly|annual|annually|quarterly|yearly|month|months|membership|subscription|plan|plans|price|pricing|cost|costs)\b/gi," ").replace(/[^\p{L}\p{N} ]/gu," ").replace(/\s+/g," ").trim();
    return query? (query.slice(0,290)+" official support membership pricing table monthly annual"):claim;
  }
  if(/\b(cricket|football|basketball|soccer)\b/i.test(claim)&&/\b(win|wins|statistics|stats|record)\b/i.test(claim))return claim.slice(0,300)+" match results wins counts by season table";
  return claim;
}
export function rankSources(claim:string,sources:Source[]):Source[]{
  const seen=new Set<string>();
  return sources.filter(s=>{
    const key=canonical(s.url);
    if(!host(s.url)||socialHost(s.url)||!/^https?:\/\//i.test(s.url)||/^(www\.)?(youtube\.com|youtu\.be|tiktok\.com)$/.test(host(s.url))||seen.has(key)||/\.(pdf|zip|xlsx?|docx?|csv)(\?|$)/i.test(s.url))return false;
    seen.add(key);return true;
  }).map((s,i)=>{
    const h=host(s.url), title=s.title??"", body=[title,s.snippet??"",s.url].join(" ");
    const tableClues=planQuestion(claim)?/\b(price|pricing|cost|membership|subscription|plans?)\b/i:/\b(table|data|statistics|counts|results|average|dataset)\b/i;
    const score=coverage(claim,body)*10+coverage(claim,title)*5+(tableClues.test(body)?2:0)+(/\.(gov|edu)$/.test(h)||/\b(support|help|docs)\./.test(h)||/-support\./.test(h)?4:0)-i*.15;
    return {s,score};
  }).sort((a,b)=>b.score-a.score).map(x=>x.s);
}

// First rows from the first document that actually has a table, so an empty
// or table-less leading document does not hide usable evidence previews.
export function previewTable(docs:DocumentResult[]):string[][]{
  return docs.find(doc=>doc.tables.length>0)?.tables[0]?.rows.slice(0,5)??[];
}

export function inspectCandidates(claim:string,sources:Source[],docs:DocumentResult[],errors:FetchError[]=[]){
  const checks:SourceCheck[]=[], collected:Candidate[]=[];
  const errorFor=(url:string)=>errors.find(error=>canonical(error.url)===canonical(url));
  for(const src of sources){
    const doc=docs.find(d=>canonical(d.url)===canonical(src.url));
    if(!doc||doc.truncated){
      const error=doc?null:errorFor(src.url);
      const detail=doc?.truncated?"Source exceeds extraction limit":
        error?.error==="selector_not_matched"?"No table found on page":
        error?.error?`Source could not be fetched (${error.error})`:"No readable page returned";
      checks.push({url:src.url,status:"unreadable",detail});continue;
    }
    const title=doc.title||src.title||host(src.url);
    const context=[title,src.snippet??"",doc.url].join(" ");
    const local:Candidate[]=[];
    doc.tables.forEach((table,i)=>{
      const comparison=table.comparison;
      if(comparison&&!planQuestion(claim)){
        const qwords=new Set(tokenize(claim));
        const groupsMatch=comparison.groups.every(g=>tokenize(g).filter(Boolean).every(w=>qwords.has(w)));
        const score=(groupsMatch?20:0)+coverage(claim,context)*6+(planQuestion(claim)?-8:0);
        local.push({comparison,url:src.url,title,table:i+1,score,match:groupsMatch?"Both group names match the question":"Check the group names and metric",rows:table.rows});
      }
      for(const plan of table.plans??[]){
        const expected=requestedCurrency(claim);
        if(expected&&plan.currency!==expected)continue;
        const region=plan.region.toLowerCase();
        const regionMatch=claim.toLowerCase().includes(region)||(region==="united states"&&/\b(us|usa)\b/i.test(claim));
        const cov=coverage(claim,context);
        if(!planQuestion(claim))continue;
        const score=10+cov*10+(regionMatch?4:0);
        local.push({plan,url:src.url,title,table:i+1,score,match:regionMatch?"Requested market matches":"Verify market and membership tier",rows:table.rows});
      }
    });
    const unique=new Map<string,Candidate>();
    for(const candidate of local){const key=candidateKey(candidate);const prior=unique.get(key);if(!prior||candidate.score>prior.score)unique.set(key,candidate);}
    const count=unique.size;
    collected.push(...unique.values());
    checks.push({url:src.url,status:count?"matched":"no-match",detail:count?`${count} compatible comparison${count===1?"":"s"}`:doc.tables.length?`${doc.tables.length} table(s), no supported comparison`:"No HTML tables"});
  }
  // The same table can appear on several pages or twice on one page; keep the
  // best-scoring copy of each distinct comparison or price list.
  return {checks,candidates:mergeCandidates(collected)};
}
export function mergeCandidates(collected:Candidate[]):Candidate[]{
  const distinct=new Map<string,Candidate>();
  for(const candidate of collected){
    const key=candidateKey(candidate), prior=distinct.get(key);
    if(!prior){distinct.set(key,candidate);continue}
    const best=candidate.score>prior.score?candidate:prior;
    const other=best===candidate?prior:candidate;
    const copies=[...(prior.corroborating??[]),...(candidate.corroborating??[]),{url:other.url,title:other.title,table:other.table}];
    distinct.set(key,{...best,corroborating:copies.filter((copy,i)=>copy.url!==best.url&&copies.findIndex(c=>c.url===copy.url)===i)});
  }
  return [...distinct.values()].sort((a,b)=>b.score-a.score);
}

// Flag differences only for matching table dimensions; this isn't proof two
// publishers describe the same population/product. The user confirms scope.
export function sameShape(a:Candidate,b:Candidate):boolean{
  if(a.plan&&b.plan){
    return a.plan.region===b.plan.region&&a.plan.tier===b.plan.tier&&a.plan.currency===b.plan.currency&&
      a.plan.plans.map(p=>p.months).join(",")===b.plan.plans.map(p=>p.months).join(",");
  }
  if(a.comparison&&b.comparison){
    const x=a.comparison,y=b.comparison;
    return x.metric===y.metric&&x.segment_label===y.segment_label&&
      x.groups.join("|")===y.groups.join("|")&&x.periods.map(p=>p.label).join("|")===y.periods.map(p=>p.label).join("|");
  }
  return false;
}
export function sourceDifferences(selected:Candidate,items:Candidate[]):Candidate[]{
  return items.filter(c=>c.url!==selected.url&&sameShape(selected,c)&&candidateKey(c)!==candidateKey(selected));
}

const socialHost=(url:string)=>/(^|\.)(facebook\.com|instagram\.com|reddit\.com|tiktok\.com|youtube\.com|youtu\.be|x\.com|twitter\.com|pinterest\.com)$/.test(host(url).toLowerCase());
export function rankProductSources(question:string,sources:Source[]):Source[]{
  return rankSources(question,sources.filter(s=>!socialHost(s.url))).sort((a,b)=>{
    const score=(s:Source)=>coverage(question,(s.title??"")+" "+s.url)*8+coverage(question,s.snippet??"")*2-(/\b(news|announcement|review|forum|discussion)\b/i.test((s.title??"")+" "+s.url)?2:0);
    return score(b)-score(a);
  });
}
export function relevantPrice(question:string,quote:{url?:string|null;title?:string;context:string;provenance:string}){
  if(quote.provenance==="manual")return true;
  if(quote.url&&socialHost(quote.url))return false;
  const tokens=terms(question).filter(t=>!["buy","buying","purchase","own","owning","rent","renting","worth","use","per","product","item"].includes(t));
  if(!tokens.length)return false;
  const text=[quote.title??"",quote.context,quote.url??""].join(" ");
  const words=new Set(tokenize(text));
  return tokens.filter(t=>words.has(t)).length>=Math.max(1,Math.ceil(tokens.length*.4));
}
export function requestedCurrency(q:string):"USD"|"INR"|"GBP"|null{
  if(/\b(india|inr)\b|₹/i.test(q))return "INR";
  if(/\b(uk|united kingdom|gbp)\b|£/i.test(q))return "GBP";
  if(/\b(united states|usa|usd|us)\b/i.test(q))return "USD";
  return null;
}
