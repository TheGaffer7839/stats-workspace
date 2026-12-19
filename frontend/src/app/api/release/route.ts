import { connection } from "next/server";

export async function GET() {
  await connection();
  const revision=process.env.NEXT_PUBLIC_BREAKPOINT_REVISION||"";
  return Response.json({
    revision:/^[0-9a-f]{40}$/.test(revision)?revision:null,
    public_demo:process.env.BREAKPOINT_PUBLIC_DEMO==="1",
  },{headers:{"Cache-Control":"no-store"}});
}
