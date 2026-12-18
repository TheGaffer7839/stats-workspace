export type Plan = { months:number; cents:number; source_label:string };
export type PlanSet = { region:string; tier:string; currency:"USD"; plans:Plan[] };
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
export const money=(cents:number)=>new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(cents/100);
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
