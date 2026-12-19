import assert from "node:assert/strict";
import {createAskRun,isAskCurrent,ASK_TIMEOUT_MESSAGE} from "../src/lib/askRun.ts";
const first = createAskRun(10);
assert.equal(isAskCurrent(first.controller,first.controller),true);
await new Promise(resolve=>first.signal.addEventListener("abort",resolve,{once:true}));
assert.equal(first.signal.reason.name,"TimeoutError");
assert.equal(first.signal.reason.message,ASK_TIMEOUT_MESSAGE);
assert.equal(isAskCurrent(first.controller,first.controller),false);
const next=createAskRun(10);
assert.equal(isAskCurrent(next.controller,first.controller),false);
next.finish();
await new Promise(resolve=>setTimeout(resolve,20));
assert.equal(next.signal.aborted,false);
next.controller.abort();
assert.equal(isAskCurrent(null,next.controller),false);
assert.equal(isAskCurrent(next.controller,next.controller),false);
console.log("PASS investigation deadline, successful completion and superseded/cancelled request guards");
// Deterministic clock: completed stages get a fresh bounded budget.
const realSetTimeout = globalThis.setTimeout;
const realClearTimeout = globalThis.clearTimeout;
let clock = 0, nextId = 0;
const timers = new Map();
globalThis.setTimeout = (fn, delay) => {
  const id = ++nextId;
  timers.set(id, {at: clock + delay, fn});
  return id;
};
globalThis.clearTimeout = id => timers.delete(id);
function advance(ms) {
  const end = clock + ms;
  while (true) {
    const due = [...timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
    if (!due) break;
    clock = due[1].at;
    timers.delete(due[0]);
    due[1].fn();
  }
  clock = end;
}
try {
  const staged = createAskRun(75);
  staged.startStage("interpret");
  advance(50);
  staged.startStage("source");
  advance(50);
  assert.equal(staged.signal.aborted, false);
  staged.startStage("answer");
  advance(70);
  staged.startStage("answer"); // Duplicate events cannot extend a stage.
  advance(5);
  assert.equal(staged.signal.reason.name, "TimeoutError");
  const stopped = createAskRun(75);
  stopped.controller.abort();
  stopped.startStage("source");
  const done = createAskRun(75);
  done.finish();
  done.startStage("answer");
  assert.equal(timers.size, 0);
} finally {
  globalThis.setTimeout = realSetTimeout;
  globalThis.clearTimeout = realClearTimeout;
}
console.log("PASS bounded stage deadlines and cancellation");
