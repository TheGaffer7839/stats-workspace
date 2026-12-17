import { generateSystemPrompt } from "@openuidev/lang-core";
import { getOpenUILibrarySpec } from "@/lib/openui/spec";
import { OPENUI_TOOL_SPECS } from "@/lib/openui/tools";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const DEFAULT_MODEL = "google/gemini-3.7-flash";
const GATEWAY_BASE_URL = "https://api.thesys.dev/v1";

interface ComposeRequestInput {
  run_id: string;
  session_id: string;
  method: string;
  question: string;
  status: string;
  design: {
    sampling: string;
    confirmed: boolean;
    variables: { name: string; role: string; unit?: string | null }[];
    group_labels?: string[];
  };
  editable_params: {
    key: string;
    type: string;
    min?: number | null;
    max?: number | null;
    choices?: (string | number | boolean)[] | null;
    step?: number | null;
  }[];
  assumptions: {
    check: string;
    passed: boolean | null;
  }[];
}

function buildSystemPrompt(): string {
  const library = getOpenUILibrarySpec();
  return generateSystemPrompt({
    library,
    promptOptions: {
      tools: OPENUI_TOOL_SPECS,
      toolCalls: true,
      bindings: true,
      builtinFunctions: false,
      preamble:
        "You compose dark Instrument Lab statistical research workspaces in OpenUI Lang using the provided tools and components.",
      additionalRules: [
        "Never write numeric literals for statistics; every value must come from a Query field. Use only the run_id provided. Choose components that fit the method, design and question.",
        "Always bind editable controls (like confidence_level, group_a, group_b) to $variables and wire them into Query(\"rerun\", { run_id: \"...\", params: { ... } }, {}) so slider/select changes rerun with no LLM call.",
        "Output ONLY valid OpenUI Lang statements with root = Stack([...]).",
      ],
      toolExamples: [
        `$confidence = 0.95
$groupA = "A"
$groupB = "B"
base = Query("get_result", { run_id: "r_1" }, {})
active = Query("rerun", { run_id: "r_1", params: { confidence_level: $confidence, group_a: $groupA, group_b: $groupB } }, {})
interp = Query("interpret", { run_id: "r_1" }, {})
cmp = Query("compare", { a: base.id, b: active.id }, {})
insight = InsightCard(active, interp, base, 12)
chart = CompareGroups(active, base, "observations", 8)
controls = ParamsPanel(active, $confidence, $groupA, $groupB, 4)
mainRow = Grid([chart, controls], 12)
diff = RunCompareCard(cmp, 12)
root = Stack([insight, mainRow, diff])`,
      ],
    },
  });
}

export async function GET() {
  const systemPrompt = buildSystemPrompt();
  return Response.json({
    configured: Boolean(process.env.THESYS_API_KEY),
    model: process.env.OPENUI_MODEL || DEFAULT_MODEL,
    systemPromptChars: systemPrompt.length,
  });
}

export async function POST(req: Request) {
  const apiKey = process.env.THESYS_API_KEY;
  if (!apiKey) {
    return Response.json(
      {
        error: "THESYS_API_KEY is not configured on the server.",
        code: "MISSING_API_KEY",
      },
      { status: 503 }
    );
  }

  let body: ComposeRequestInput;
  try {
    body = (await req.json()) as ComposeRequestInput;
  } catch {
    return Response.json({ error: "Invalid JSON payload" }, { status: 400 });
  }

  if (!body?.run_id || !body?.session_id || !body?.method) {
    return Response.json(
      { error: "run_id, session_id, and method are required." },
      { status: 400 }
    );
  }

  // Whitelist strictly non-numeric/non-statistic metadata for the LLM
  const safeContext: ComposeRequestInput = {
    run_id: body.run_id,
    session_id: body.session_id,
    method: body.method,
    question: body.question,
    status: body.status,
    design: {
      sampling: body.design?.sampling ?? "unknown",
      confirmed: Boolean(body.design?.confirmed),
      variables: Array.isArray(body.design?.variables)
        ? body.design.variables.map((v) => ({
            name: String(v.name),
            role: String(v.role),
            ...(v.unit ? { unit: String(v.unit) } : {}),
          }))
        : [],
      ...(Array.isArray(body.design?.group_labels)
        ? { group_labels: body.design.group_labels.map(String) }
        : {}),
    },
    editable_params: Array.isArray(body.editable_params)
      ? body.editable_params.map((p) => ({
          key: String(p.key),
          type: String(p.type),
          ...(p.min !== undefined ? { min: p.min } : {}),
          ...(p.max !== undefined ? { max: p.max } : {}),
          ...(p.choices !== undefined ? { choices: p.choices } : {}),
          ...(p.step !== undefined ? { step: p.step } : {}),
        }))
      : [],
    assumptions: Array.isArray(body.assumptions)
      ? body.assumptions.map((a) => ({
          check: String(a.check),
          passed: a.passed === null ? null : Boolean(a.passed),
        }))
      : [],
  };

  const model = process.env.OPENUI_MODEL || DEFAULT_MODEL;
  const systemPrompt = buildSystemPrompt();

  const upstream = await fetch(`${GATEWAY_BASE_URL}/chat/completions`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
      stream: true,
      messages: [
        { role: "system", content: systemPrompt },
        {
          role: "user",
          content: `Compose the Instrument Lab layout for this statistical run (no statistic values provided; fetch via Query tools):\n${JSON.stringify(
            safeContext,
            null,
            2
          )}`,
        },
      ],
    }),
    signal: req.signal,
  });

  if (!upstream.ok || !upstream.body) {
    const errText = await upstream.text().catch(() => "Gateway error");
    return Response.json(
      {
        error: `OpenUI Gateway error (${upstream.status}): ${errText}`,
        code: "GATEWAY_ERROR",
      },
      { status: upstream.status || 502 }
    );
  }

  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const reader = upstream.body!.getReader();
      let buffer = "";
      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() ?? "";

          for (const rawLine of lines) {
            const line = rawLine.trim();
            if (!line || !line.startsWith("data:")) continue;
            const payload = line.slice(5).trim();
            if (payload === "[DONE]") continue;
            try {
              const parsed = JSON.parse(payload) as {
                choices?: { delta?: { content?: string } }[];
              };
              const chunk = parsed.choices?.[0]?.delta?.content;
              if (chunk) {
                controller.enqueue(encoder.encode(chunk));
              }
            } catch {
              // ignore partial SSE JSON
            }
          }
        }
      } catch (err) {
        controller.error(err);
      } finally {
        controller.close();
      }
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
    },
  });
}
