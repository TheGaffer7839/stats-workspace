// Node 24. Resolve the same TypeScript aliases as Next without starting a server.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

registerHooks({
  resolve(name, context, next) {
    if (name.startsWith("@/")) {
      return next(new URL("../src/" + name.slice(2) + ".ts", import.meta.url).href, context);
    }
    if (name.startsWith("./") && context.parentURL?.endsWith(".ts")) {
      return next(name + ".ts", context);
    }
    return next(name, context);
  },
});

const { POST } = await import("../src/app/api/compose/route.ts");
process.env.THESYS_API_KEY = "offline-test-only";
delete process.env.OPENUI_BASE_URL;
delete process.env.OPENUI_MODEL;
const metadata = {
  question: "Compare scores", method: "welch_t", status: "success",
  run_id: "run", session_id: "session",
  design: {
    sampling: "independent", confirmed: true, group_labels: ["A", "B"],
    variables: [{ name: "score", role: "value" }],
  },
  editable_params: [{ key: "confidence_level", type: "number", min: 0.5, max: 0.999, step: 0.01 }],
  assumptions: [{ check: "Normality", passed: null }],
};
const marker = 834672.123456;
const injected = structuredClone(metadata);
Object.assign(injected, {
  stats: [{ value: marker }], test: { p: marker }, effect: { value: marker },
  data: { observations: [marker] }, provenance: { seed: marker }, integrity: { bh: marker },
});
injected.design.groups = [{ label: "A", n: marker }];
injected.design.variables[0].mean = marker;
injected.editable_params[0].value = marker;
injected.editable_params[0].choices = [marker];
injected.assumptions[0].detail = String(marker);

let calls = 0;
globalThis.fetch = async (url, { body }) => {
  assert.equal(url, "https://api.thesys.dev/v1/chat/completions");
  calls++;
  assert.ok(!body.includes(String(marker)));
  const { messages } = JSON.parse(body);
  assert.equal(messages.length, 2);
  assert.match(messages[0].content, /ParamsPanel/);
  const user = messages[1].content;
  assert.deepEqual(JSON.parse(user.slice(user.indexOf("{"))), metadata);
  return new Response("data: [DONE]\n\n");
};
const send = (payload) => POST(new Request("http://localhost/api/compose", {
  method: "POST", body: JSON.stringify(payload),
}));
assert.equal((await send(injected)).status, 200);
assert.equal((await send({ ...metadata, question: { stats: [marker] } })).status, 400);
assert.equal((await send({ ...metadata, editable_params: [{ ...metadata.editable_params[0], min: { p: marker } }] })).status, 400);
assert.equal(calls, 1);
console.log("PASS compose sent only approved metadata. Nested statistic injections rejected before fetch.");

process.env.OPENUI_BASE_URL = "https://provider.example/custom/v1///";
process.env.OPENUI_MODEL = "test/model";
globalThis.fetch = async (url, { body, redirect }) => {
  assert.equal(url, "https://provider.example/custom/v1/chat/completions");
  assert.equal(redirect, "error");
  const payload = JSON.parse(body);
  assert.deepEqual(Object.keys(payload).sort(), ["messages", "model", "stream"]);
  assert.equal(payload.model, "test/model");
  assert.equal(payload.stream, true);
  assert.match(payload.messages[0].content, /scatter = CompareGroups/);
  const events = ["root = ", "Stack([row])"].map((content) =>
    "data: " + JSON.stringify({ choices: [{ delta: { content } }] }) + "\r\n\r\n"
  );
  return new Response(events.join("") + "data: [DONE]\n\n");
};
const custom = await send({ ...metadata, method: "pearson" });
assert.equal(await custom.text(), "root = Stack([row])");
globalThis.fetch = async () => new Response("private provider detail", { status: 429 });
const failed = await send(metadata);
assert.equal(failed.status, 502);
assert.doesNotMatch(await failed.text(), /private provider detail/);
globalThis.fetch = async () => { throw new Error("connection failure"); };
assert.equal((await send(metadata)).status, 502);
delete process.env.THESYS_API_KEY;
assert.equal((await send(metadata)).status, 503);
console.log("PASS default and custom provider routes, streaming, provider failures and missing key.");
