import assert from "node:assert/strict";
import {answerFallback, validAnswerReport} from "../src/app/brain/answer-spec.ts";
for (let mask=0; mask<16; mask++) {
  const shape={chart:!!(mask&1),table:!!(mask&2),evidence:!!(mask&4),caveats:!!(mask&8)};
  assert.ok(validAnswerReport(answerFallback(shape),shape),JSON.stringify(shape));
}
const shape={chart:true,table:true,evidence:true,caveats:true};
assert.ok(validAnswerReport("root = AnswerReport([Headline(), Evidence(), Observations(), Visualization(), Limitations()])",shape));
for (const invalid of [
  "root = AnswerReport([Headline(), Evidence()])",
  "root = AnswerReport([Evidence(), Headline(), Observations(), Visualization(), Limitations()])",
  "root = AnswerReport([Headline(), Evidence(), Evidence(), Visualization(), Limitations()])",
  "root = AnswerReport([Headline(), Evidence(), Observations(), Visualization(), Fake()])",
  "root = AnswerReport([Headline(), Evidence(), Observations(), Visualization(), Limitations()",
]) assert.equal(validAnswerReport(invalid,shape),false,invalid);
console.log("PASS all 16 OpenUI answer shapes, reorder, missing/duplicate/invalid instruments");
