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
globalThis.fetch = async (_url, { body }) => {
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
