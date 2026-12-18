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
export function currencyText(cents:number,currency:Currency){
  return new Intl.NumberFormat(currency==="INR"?"en-IN":currency==="GBP"?"en-GB":"en-US",{style:"currency",currency,maximumFractionDigits:2}).format(cents/100);
}
export type Quote={token:string;cents:number;currency:Currency|"EUR"|"DOLLAR_UNSPECIFIED";context:string;url?:string|null;title?:string;merchant?:string;provenance:"page"|"shopping"|"manual";truncated?:boolean;historical?:boolean};
export function compatible(q:Quote,market:Market){
  return Number.isSafeInteger(q.cents)&&q.cents>0&&q.cents<=100_000_000&&(q.currency===currencies[market]||(market==="us"&&q.currency==="DOLLAR_UNSPECIFIED"));
}
