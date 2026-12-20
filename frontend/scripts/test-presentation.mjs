import assert from "node:assert/strict";
import {canShowNearby} from "../src/app/brain/nearby.ts";
import {limits} from "../src/app/brain/range.ts";
import {tableMeasures} from "../src/app/brain/observations.ts";

const span = limits(-4, 11);
assert.equal(span.clamp(-90), -4);
assert.equal(span.clamp(20), 11);
assert.equal(span.step, 1);
assert.ok(limits(.012, .018).step < .001);
const table = {columns:["day","score","quote"],rows:[["Monday",2,"100 points"],["Friday",-5,"more"]]};
assert.deepEqual(tableMeasures(table), [{dimension:"day", name:"score", marks:[
  {label:"Monday",value:2,display:"2"}, {label:"Friday",value:-5,display:"-5"}]}]);
assert.deepEqual(tableMeasures({columns:["year","count"],rows:[[2000,10],[2000,12]]}), []);
assert.deepEqual(tableMeasures({columns:["item","note"],rows:[["A","some 33"],["B","15"]]}), []);
assert.equal(tableMeasures({columns:["place","year","score"],rows:[["A",2000,0],["A",2001,10]]})[0].dimension,"year");
console.log("Presentation controls passed");
const done = {status:"answered",kind:"rank"};
assert.equal(canShowNearby(false,done),true);
assert.equal(canShowNearby(false,done,true),false);
assert.equal(canShowNearby(true,done),false);
assert.equal(canShowNearby(false,{...done,kind:"clarify"}),false);
for(const status of ["missing","analysis"]) assert.equal(canShowNearby(false,{status}),false);
assert.equal(canShowNearby(false,null),false);
assert.deepEqual(tableMeasures({columns:["finding","figures"],rows:[["A","1"],["B","2"]]}), []);
const {plotMeasures} = await import("../src/app/brain/observations.ts");
const bins = plotMeasures({kind:"histogram",bins:[{label:"0–2",count:4},{label:"2–4",count:9}]},[]);
assert.equal(bins[0].marks[1].value,9);
