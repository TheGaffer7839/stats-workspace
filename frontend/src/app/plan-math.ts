export type Plan = { months:number; cents:number; source_label:string };
export type PlanCurrency = "USD"|"INR"|"GBP";
export type PlanSet = { region:string; tier:string; currency:PlanCurrency; plans:Plan[] };
export type Schedule = { cents:number; covered:number; counts:number[] };

// Exact integer cents. Positive terms/costs mean no optimal purchase covers
// more than requested + longest term - 1 months.
export function optimize(plans:Plan[], months:number):Schedule {
  if(!plans.length||!Number.isInteger(months)||months<1||months>24||plans.some(p=>!Number.isSafeInteger(p.cents)||p.cents<=0||!Number.isInteger(p.months)||p.months<1||p.months>24)) throw Error("Invalid plan data");
  const max=months+Math.max(...plans.map(p=>p.months))-1;
  const dp:(Schedule|null)[]=Array(max+1).fill(null);
  dp[0]={cents:0,covered:0,counts:plans.map(()=>0)};
  for(let m=0;m<=max;m++){
    const prev=dp[m];if(!prev)continue;
    plans.forEach((p,i)=>{
      const next=m+p.months;if(next>max)return;
      const counts=prev.counts.map((v,j)=>v+(i===j?1:0));
      const candidate={cents:prev.cents+p.cents,covered:next,counts};
      const old=dp[next];
      if(!old||candidate.cents<old.cents||(candidate.cents===old.cents&&counts.reduce((a,b)=>a+b,0)<old.counts.reduce((a,b)=>a+b,0)))dp[next]=candidate;
    });
  }
  const options=dp.slice(months).filter((x):x is Schedule=>!!x);
  return options.reduce((a,b)=>b.cents<a.cents?b:a);
}
export const money=(cents:number,currency:PlanCurrency="USD")=>new Intl.NumberFormat(currency==="INR"?"en-IN":currency==="GBP"?"en-GB":"en-US",{style:"currency",currency}).format(cents/100);
export const initialBudget=(data:PlanSet)=>optimize(data.plans,12).cents;
export const fixedCost=(plan:Plan,months:number)=>Math.ceil(months/plan.months)*plan.cents;

// First horizon at which including a longest term strictly beats every
// schedule made exclusively of shorter terms. Ties are not switches.
export function firstLongTermSwitch(plans:Plan[]):number|null {
  if(plans.length<2)return null;
  const long=Math.max(...plans.map(p=>p.months));
  const short=plans.filter(p=>p.months<long);
  if(!short.length)return null;
  for(let m=1;m<=24;m++)if(optimize(plans,m).cents<optimize(short,m).cents)return m;
  return null;
}

// Highest integer-cent price for the longest term at which it is strictly
// beneficial compared with every schedule of shorter terms, for this duration.
// Monotonicity: increasing one term price cannot decrease the optimum.
export function longestTermCeiling(plans:Plan[],months:number):number|null{
  if(plans.length<2)return null;
  const longest=Math.max(...plans.map(p=>p.months));
  const short=plans.filter(p=>p.months!==longest);
  if(!short.length)return null;
  const reference=optimize(short,months).cents;
  const beats=(price:number)=>optimize(plans.map(p=>p.months===longest?{...p,cents:price}:p),months).cents<reference;
  let low=0,high=reference;
  while(low+1<high){
    const mid=Math.floor((low+high)/2);
    if(beats(mid))low=mid;else high=mid;
  }
  return low>0?low:null;
}
