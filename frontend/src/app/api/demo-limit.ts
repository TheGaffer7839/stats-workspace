// Shared process-local quota; public JIT demos should run as a single instance.
export function createQuota(maximum:number,windowMs=3600_000,clock=Date.now) {
 const limit=Math.max(1,Math.min(1000,maximum));
 const timestamps:number[]=[];
 return ()=>{
   const now=clock();
   while(timestamps.length&&timestamps[0]<=now-windowMs)timestamps.shift();
   if(timestamps.length>=limit)return false;
   timestamps.push(now);return true;
 };
}
const env=Number(process.env.BREAKPOINT_COMPOSE_HOURLY??"60");
const quota=createQuota(Number.isSafeInteger(env)?env:60);
export function publicDemo(){return process.env.BREAKPOINT_PUBLIC_DEMO==="1"}
export function permitComposition(){return !publicDemo()||quota()}
