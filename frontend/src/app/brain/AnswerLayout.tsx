"use client";
import {Children, createContext, useContext, useEffect, useState, type ReactNode} from "react";
import {createLibrary, defineComponent, Renderer} from "@openuidev/react-lang";
import {parseMessage} from "@openuidev/lang-core";
import {z} from "zod/v4";
import {answerFallback, descriptions, validAnswerReport, type AnswerShape, type Instrument} from "./answer-spec";
import LayoutDetails from "../LayoutDetails";

type Slots = Partial<Record<Instrument, ReactNode>>;
const Context = createContext<Slots>({});
const leaf = (name: Instrument) => defineComponent({name, description: descriptions[name], props: z.object({}),
  component: function InstrumentView() {return <>{useContext(Context)[name]}</>;}});
const Headline = leaf("Headline"), Visualization = leaf("Visualization"), Observations = leaf("Observations"), Evidence = leaf("Evidence"), Limitations = leaf("Limitations");
const Report = defineComponent({name: "AnswerReport", description: "Arrange the available instruments without writing any data.",
  props: z.object({children: z.array(z.union([Headline.ref, Visualization.ref, Observations.ref, Evidence.ref, Limitations.ref]))}),
  component: ({props, renderNode}) => <div data-testid="openui-answer">{Children.toArray(renderNode(props.children))}</div>});
const library = createLibrary({root: "AnswerReport", components: [Report, Headline, Visualization, Observations, Evidence, Limitations]});

/** The complete answer is rendered immediately. Optional composition cannot delay or remove it. */
export default function AnswerLayout({question, slots, shape, compose = true}: {
  question: string; slots: Slots; shape: AnswerShape; compose?: boolean;
}) {
  const fallback = answerFallback(shape);
  const [generated, setGenerated] = useState<{key: string; program: string} | null>(null);
  const [settledKey, setSettledKey] = useState("");
  const {chart, table, evidence, caveats} = shape;
  const key = question + "|" + fallback;
  const program = generated?.key === key ? generated.program : fallback;
  const eligible = compose && [chart, table, evidence, caveats].filter(Boolean).length >= 2;
  const streaming = eligible && settledKey !== key;
  useEffect(() => {
    if (!eligible || settledKey === key) return;
    const controller = new AbortController();
    let active = true;
    const timeout = setTimeout(() => controller.abort(), 8000);
    (async () => {
      try {
        const response = await fetch("/api/investigation", {method: "POST", headers: {"Content-Type": "application/json"},
          signal: controller.signal, body: JSON.stringify({kind: "answer", claim: question.slice(0,400), answerShape: {chart, table, evidence, caveats}})});
        if (!response.ok || !response.body) return;
        const reader = response.body.getReader(), decoder = new TextDecoder();
        let text = "";
        while (true) {
          const {done, value} = await reader.read();
          text += decoder.decode(value, {stream: !done});
          if (text.length > 4000) {await reader.cancel(); return;}
          if (done) break;
        }
        if (active && validAnswerReport(text, {chart, table, evidence, caveats}))
          setGenerated({key, program: parseMessage(text).content});
      } catch { /* deterministic layout remains visible */ }
      finally {clearTimeout(timeout); if (active) setSettledKey(key);}
    })();
    return () => {active = false; clearTimeout(timeout); controller.abort();};
  }, [question, key, chart, table, evidence, caveats, eligible, settledKey]);
  return <Context.Provider value={slots}>
    <Renderer library={library} response={program} isStreaming={false}/>
    <LayoutDetails program={program} status={generated?.key === key ? "AI-generated OpenUI layout" : "Default OpenUI layout"} streaming={streaming && compose} quiet/>
  </Context.Provider>;
}
