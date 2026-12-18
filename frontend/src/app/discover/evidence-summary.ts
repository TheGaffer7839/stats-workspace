type Passage = {quote:string;clipped:boolean;quantities:string[]};
const normalize = (value:string) => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu," ").trim();

export function evidenceTakeaway(title:string|undefined, passages:Passage[], comparison:boolean){
 const heading=normalize(title??"");
 const seen=new Set<string>();
 const quotes=passages.filter(({quote})=>{
  const key=normalize(quote);
  // Eliminate repeated headings, not substantive assertions from the source.
  if(!key||seen.has(key)||(heading&&(key===heading||(key.length>=24&&heading.startsWith(key+" ")))))return false;
  seen.add(key);
  return true;
 });
 if(!quotes.length)return {badge:"No usable excerpt",headline:"This source didn’t give us usable evidence.",why:"Try another source rather than relying on the search result alone.",quotes};
 if(comparison)return {badge:"Source text only",headline:"This source does not verify comparable values.",why:"We can’t recommend a winner from these excerpts. Look for the same market, clearly named plans, and explicit billing terms.",quotes};
 return {badge:"Source text only",headline:"We found source excerpts, not a verified answer.",why:"Open the original quotes to check what the source actually says.",quotes};
}

export function chooseDataStep({research,comparison,matched,reading,previewCount,busy}:{research:boolean;comparison:boolean;matched:boolean;reading:boolean;previewCount:number;busy:string|null}): {label:string;state:"active"|"done"|"review"|"pending";description?:string}{
 const label=research?"Review evidence":comparison?"Verify comparison":"Choose data";
 if(busy==="import"||busy==="preview"||busy==="read")return {label,state:"active"};
 if((research&&reading)||(comparison&&matched))return {label,state:"done"};
 if(reading||previewCount>0)return {label,state:"review",description:comparison?"Comparable data still needed":"Choose a table to continue"};
 return {label,state:"pending"};
}
