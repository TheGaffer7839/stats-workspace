type CostReceipt={run_id?:string;cache_hit?:boolean;reported_cost:{value:number}};
/** Count each upstream run once, even if its receipt is returned by the cache again. */
export function receiptTotals(receipts:CostReceipt[]){
 const ids=new Set<string>();
 let recorded=0, fresh=0, unique=0, cached=0;
 // A fresh receipt may coexist with cached copies; count fresh originals first.
 const ordered=[...receipts].sort((a,b)=>Number(!!a.cache_hit)-Number(!!b.cache_hit));
 for(const r of ordered){
   if(r.cache_hit)cached++;
   if(r.run_id && ids.has(r.run_id))continue;
   if(r.run_id)ids.add(r.run_id);
   unique++;
   const cost=r.reported_cost.value;
   if(Number.isFinite(cost)&&cost>=0){recorded+=cost;if(!r.cache_hit)fresh+=cost;}
 }
 return {unique,cached,recorded,fresh};
}
