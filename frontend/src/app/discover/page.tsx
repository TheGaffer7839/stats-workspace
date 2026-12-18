import DiscoveryPage from "./DiscoveryPage";
export const metadata={title:"Find evidence · Breakpoint",description:"Find, inspect and confirm a public dataset before calculating."};
export default async function Page({searchParams}:{searchParams:Promise<{q?:string}>}){
  const params=await searchParams;
  return <DiscoveryPage initial={typeof params.q==="string"?params.q.slice(0,400):""}/>;
}
