export const caseQuestions = {
  subscriptions: "When is an annual Nintendo Switch Online membership cheaper than monthly or quarterly? (US)",
  airline: "Historical airline data: which was more punctual, AA (Alaska Airlines) or AW (America West), across five cities?",
} as const;
export function readEntry(search: string) {
  const params = new URLSearchParams(search);
  const key = params.get("case");
  const q = params.get("q")?.trim().slice(0,400);
  if (key === "subscriptions" || key === "airline") return { kind: key, question: caseQuestions[key] } as const;
  if (key === "baseball") return { kind: "baseball" } as const;
  if (q && q.length >= 3) return { kind: "question", question: q } as const;
  return { kind: "football" } as const;
}
export function entryHref(mode: "comparison"|"ownership", question: string) {
  const q = question.trim().slice(0,400);
  const kind=classifyQuestion(q);
  if(kind==="plans")return "/investigate?q="+encodeURIComponent(subscriptionQuestion(q));
  return (mode==="ownership"||kind==="ownership"?"/decision?product=":"/investigate?q=") + encodeURIComponent(q);
}

/** Known invalid currency/region pairing: require an explicit choice instead of silently correcting it. */
export function currencyClarification(question:string) {
  if (!/\b(?:chinese|china(?:'s)?)\s+euros?\b/i.test(question)) return null;
  return {message:"There is no Chinese euro. China uses the yuan (CNY). Which comparison did you mean?",options:[
    {label:"Chinese yuan vs US dollar",question:"Historical exchange rates: CNY vs USD over the past year"},
    {label:"Euro vs US dollar",question:"Historical exchange rates: EUR vs USD over the past year"},
  ]};
}
function isCurrencyComparison(question:string){
  const names=question.match(/\b(?:yuan|renminbi|CNY|EUR|USD|euro|dollars?|yen|JPY|rupees?|INR|GBP|pounds?)\b/gi)??[];
  return names.length>=2&&/\b(?:vs\.?|versus|between|against|exchange|currency|currencies|forex)\b/i.test(question);
}

/** High-confidence local routing: no extra model or paid lookup required. */
export function classifyQuestion(question:string):"plans"|"ownership"|"rates"{
  if(currencyClarification(question)||isCurrencyComparison(question))return "rates";
  if(/\b(efficient|efficiency|performance|quality|benchmark|accuracy|speed)\b/i.test(question))return "rates";
  if(/\b(subscription|membership|streaming plans?|billing period|subscription plans?)\b/i.test(question)||
     /\b(monthly|quarterly)\b/i.test(question)&&/\b(annual|annually|yearly|quarterly|12.month)\b/i.test(question))return "plans";
  if(/\b(buy|buying|purchase|own|owning|rent|renting)\b/i.test(question)&&/\b(pay per use|per use|rent|renting|recurring|every time|every day|daily|break.even|cheaper|worth it|instead of)\b/i.test(question))return "ownership";
  return "rates";
}
export function subscriptionQuestion(q:string,market?:"us"|"in"|"gb"){
  const clean=q.trim().slice(0,300);
  const region=market==="in"?"India":market==="gb"?"United Kingdom":market==="us"?"United States":"";
  const explicit=/\b(india|inr|united states|usa|us|uk|united kingdom|gbp)\b|₹|£/i.test(clean);
  const scoped=region&&!explicit?clean+" ("+region+")":clean;
  return /\b(monthly|annual|yearly|quarterly|billing|cheaper|compare)\b/i.test(scoped)?scoped:"When is a longer "+scoped+" plan cheaper than monthly?";
}
export function needsTeamScope(q:string){
  return /\b(cricket|football|basketball|soccer|baseball)\b/i.test(q)&&/\b(teams|team stats|standings|rankings|all teams)\b/i.test(q)&&!/\b(vs\.?|versus|against|between)\b/i.test(q);
}

/** Choose the measured column, not its values, from explicit wording. */
export function requestedMeasure(entryId: string, question: string): string | undefined {
  if(entryId!=="weather-open-meteo")return undefined;
  if(/\b(rain|rainfall|precipitation|rainy)\b/i.test(question))return "precipitation_sum";
  if(/\b(maximum|highest|hottest)\b/i.test(question))return "temperature_2m_max";
  if(/\b(minimum|lowest|coldest)\b/i.test(question))return "temperature_2m_min";
}
