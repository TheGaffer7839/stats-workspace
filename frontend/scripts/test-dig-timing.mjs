import assert from "node:assert/strict";
import {digTimeline, finishActiveSteps} from "../src/lib/digTiming.ts";
const event = (step, start, at, state="done") => ({step, start, at, state, label: step});
const steps = {
  interpret: event("interpret", 1000, 8500),
  source: event("source", 8500, 21800),
  answer: event("answer", 21800, 71500),
};
const finished = digTimeline(steps, false, 1000000);
assert.equal(finished.total, 70500);
assert.deepEqual(finished.lane("interpret"), {duration:7500,left:0,width:7500/70500*100});
assert.equal(finished.lane("source").left, 7500/70500*100);
assert.equal(finished.lane("answer").width, 49700/70500*100);
assert.equal(finished.lane("answer").left + finished.lane("answer").width, 100);
const running = {...steps, answer:event("answer",21800,21800,"active")};
assert.equal(digTimeline(running,true,20000).total,20800); // stale tick never moves time backwards
assert.equal(digTimeline(running,true,25800).lane("answer").duration,4000);
const stopped = finishActiveSteps(running,25800,"stopped");
assert.equal(stopped.answer.state,"stopped");
assert.equal(digTimeline(stopped,false,999999).lane("answer").duration,4000);
assert.equal(finishActiveSteps(running,25800,"error").answer.at,25800);
assert.equal(digTimeline({interpret:steps.interpret,answer:event("answer",undefined,8500)},false,10000).lane("answer"),null);
assert.equal(digTimeline({},false,10000),null);
console.log("PASS relative timing, frozen elapsed time, stop/timeout and direct answers");
