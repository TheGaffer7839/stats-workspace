const BREAKPOINT = process.env.BREAKPOINT_URL ?? "http://127.0.0.1:8710";
const OPS = new Set(["offers", "run", "share"]);

/** Breakpoint's own analysis on data the page already has. Python computes; no model is called. */
export async function POST(request: Request) {
  const body = await request.json().catch(() => null) as {op?: unknown; table?: unknown; id?: unknown; agree?: unknown; n?: unknown} | null;
  const op = typeof body?.op === "string" && OPS.has(body.op) ? body.op : null;
  if (!op || !body) return Response.json({error: "Unknown analysis request."}, {status: 400});
  const payload = op === "offers" ? body.table : op === "run" ? {table: body.table, id: body.id} : {agree: body.agree, n: body.n};
  const text = JSON.stringify(payload ?? null);
  if (text.length > 2_000_000) return Response.json({error: "Too much data for one analysis."}, {status: 413});
  try {
    const response = await fetch(`${BREAKPOINT}/${op}`, {method: "POST", headers: {"Content-Type": "application/json"},
      body: text, cache: "no-store", signal: AbortSignal.timeout(20_000)});
    if (!response.ok) return Response.json({error: "That analysis could not run."}, {status: 502});
    return Response.json(await response.json(), {headers: {"Cache-Control": "no-store"}});
  } catch {
    return Response.json({error: "Breakpoint's analysis is not reachable right now."}, {status: 503});
  }
}
