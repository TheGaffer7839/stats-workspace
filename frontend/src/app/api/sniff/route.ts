import type {Sniffed} from "@/app/brain/nearby";

const SNIFF = process.env.SNIFF_URL ?? "http://127.0.0.1:8700";
const NOTHING: Sniffed = {state: "done", finds: 0, suggestions: []};

/** Start or follow the sniffer for a claim. Suggestions are a bonus, so a missing sniffer simply means none. */
export async function POST(request: Request) {
  const body = await request.json().catch(() => null) as {claim?: unknown} | null;
  const claim = typeof body?.claim === "string" ? body.claim.trim() : "";
  if (claim.length < 3 || claim.length > 400) return Response.json({error: "A claim of 3 to 400 characters is needed."}, {status: 400});
  try {
    const response = await fetch(SNIFF + "/sniff", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({claim}), cache: "no-store", signal: AbortSignal.timeout(8000)});
    return Response.json(response.ok ? await response.json() : NOTHING, {headers: {"Cache-Control": "no-store"}});
  } catch {
    return Response.json(NOTHING, {headers: {"Cache-Control": "no-store"}});
  }
}
