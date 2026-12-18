export type Market = "us"|"in"|"gb";
export type Currency = "USD"|"INR"|"GBP";
export const currencies:Record<Market,Currency>={us:"USD",in:"INR",gb:"GBP"};
export type Inputs={upfront:number;outside:number;own:number;maintenance:number;uses:number;months:number};
export function calculate(input:Inputs){
  const {upfront,outside,own,maintenance,uses,months}=input;
  if([upfront,outside,own,maintenance,uses,months].some(n=>!Number.isSafeInteger(n)||n<0)||months<1||months>36||uses>120||[upfront,outside,own,maintenance].some(n=>n>100_000_000))throw Error("Scenario values out of bounds");
  const buy=upfront+months*(own*uses+maintenance), repeat=months*outside*uses;
  const saving=(outside-own)*uses-maintenance;
  const firstWin=saving>0?Math.floor(upfront/saving)+1:null;
  const minimumUses=outside>own?Math.floor((upfront+maintenance*months)/((outside-own)*months))+1:null;
  return {buy,repeat,gap:repeat-buy,saving,firstWin,minimumUses,leader:buy<repeat?"buy":buy>repeat?"repeat":"tie"} as const;
}
/** Include the active scenario plus a representative range of valid usage and duration values. */
export function scenarioGrid(input:Inputs){
  calculate(input);
  const unique=(values:number[])=>[...new Set(values)].sort((a,b)=>a-b);
  const months=unique([1,3,6,12,24,36,input.months]);
  const uses=unique([0,5,10,20,40,80,120,input.uses]);
  return {months,rows:uses.map(use=>({uses:use,cells:months.map(month=>({months:month,...calculate({...input,uses:use,months:month})}))}))};
}
export function currencyText(cents:number,currency:Currency){
  return new Intl.NumberFormat(currency==="INR"?"en-IN":currency==="GBP"?"en-GB":"en-US",{style:"currency",currency,maximumFractionDigits:2}).format(cents/100);
}
export type Quote={token:string;cents:number;currency:Currency|"EUR"|"DOLLAR_UNSPECIFIED";context:string;url?:string|null;title?:string;merchant?:string;provenance:"page"|"shopping"|"manual";truncated?:boolean;historical?:boolean};
export function compatible(q:Quote,market:Market){
  return Number.isSafeInteger(q.cents)&&q.cents>0&&q.cents<=100_000_000&&(q.currency===currencies[market]||(market==="us"&&q.currency==="DOLLAR_UNSPECIFIED"));
}
