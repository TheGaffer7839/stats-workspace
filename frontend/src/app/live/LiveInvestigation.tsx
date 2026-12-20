"use client";
import {useEffect, useMemo, useRef, useState} from "react";
import {ArrowUpRight, Check, ChevronDown, CircleHelp, Scale, X, type LucideIcon} from "lucide-react";
import type {LiveFeed, LiveTopic, Verdict} from "./types";
import styles from "./live.module.css";
import RunNumbers from "@/app/breakpoint/RunNumbers";

const PLATFORM: Record<string, string> = {x: "X", tiktok: "TikTok", reddit: "Reddit", youtube: "YouTube",
  threads: "Threads", instagram: "Instagram", facebook: "Facebook"};
const VERDICT: Record<Verdict, {label: string; icon: LucideIcon}> = {
  supported: {label: "The evidence backs it", icon: Check},
  contradicted: {label: "The evidence goes against it", icon: X},
  mixed: {label: "The evidence is mixed", icon: Scale},
  inconclusive: {label: "Not settled yet", icon: CircleHelp},
};

/** Trending topics: what people say, how many agree, and what the dig found. */
export default function LiveInvestigation() {
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  const [gone, setGone] = useState(false);

  useEffect(() => {
    let timer = 0, stopped = false, loaded = false;
    const load = async () => {
      let again = false;
      try {
        const response = await fetch("/api/live", {cache: "no-store"});
        if (!response.ok) throw new Error(String(response.status));
        const next = await response.json() as LiveFeed;
        if (stopped) return;
        loaded = true;
        setFeed(next);
        again = next.topics.some(t => t.state !== "done");
      } catch {
        if (stopped) return;
        if (!loaded) setGone(true); else again = true;
      }
      if (again) timer = window.setTimeout(load, 15000);
    };
    void load();
    return () => {stopped = true; window.clearTimeout(timer);};
  }, []);

  if (gone || feed?.topics.length === 0) return null;
  return <section className={styles.live} aria-labelledby="live-title" data-testid="live">
    <div className={styles.head}>
      <h2 id="live-title"><span className={styles.beat} aria-hidden/>Live investigation</h2>
      <p>What people are arguing about online, and what the evidence says.</p>
    </div>
    <div className={styles.topics}>
      {feed ? feed.topics.map(t => <Topic key={t.claim} topic={t}/>)
        : [0, 1].map(i => <div key={i} className={styles.ghost} aria-hidden/>)}
    </div>
  </section>;
}

function Topic({topic}: {topic: LiveTopic}) {
  const ref = useRef<HTMLElement>(null);
  const [seen, setSeen] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => {if (e.isIntersecting) {setSeen(true); io.disconnect();}}, {threshold: .3});
    io.observe(el);
    return () => io.disconnect();
  }, []);
  const finding = topic.state === "done" ? topic.finding : null;
  const share = Math.round(topic.agree / topic.n * 100);
  const verdict = finding && VERDICT[finding.verdict];
  const Icon = verdict?.icon;
  return <article ref={ref} className={styles.topic} data-verdict={finding?.verdict ?? "checking"} data-seen={seen || undefined}>
    <span className={styles.glow} aria-hidden/>
    <div className={styles.top}><span>{topic.topic}</span>
      <span className={styles.platforms}>{topic.platforms.map(p => PLATFORM[p] ?? p).join(" · ")}</span></div>
    <h3>“{topic.claim}”</h3>
    <div className={styles.people}>
      <Crowd agree={topic.agree} n={topic.n}/>
      <p><b>{share}%</b> of {topic.n} agree</p>
    </div>
    <div className={styles.verdict} aria-live="polite">
      {verdict && Icon ? <><span className={styles.pill}><Icon size={14}/> {verdict.label}</span>
        <p className={styles.finding} data-open={open || undefined}>{finding.text}</p>
        {finding.pending && <p className={styles.held}>A newer check leaned “{VERDICT[finding.pending.verdict].label.toLowerCase()}”.
          Holding this read until another check agrees.</p>}
        {open && <div className={styles.more}>
          {finding.open.length > 0 && <><h4>Still not settled</h4><ul>{finding.open.map(o => <li key={o}>{o}</li>)}</ul></>}
          {finding.sources.length > 0 && <><h4>Sources</h4><ul>{finding.sources.map(s => <li key={s.url}>
            <a href={s.url} target="_blank" rel="noreferrer">{s.title} <ArrowUpRight size={11}/></a></li>)}</ul></>}
        </div>}
        {finding.sources.length > 0 && <button type="button" className={styles.toggle} aria-expanded={open} onClick={() => setOpen(o => !o)}>
          {open ? "Show less" : "See what it found"} <ChevronDown size={14}/></button>}
      </> : <span className={styles.pill}><span className={styles.dots} aria-hidden><i/><i/><i/></span>
        {topic.state === "checking" ? "Digging for the evidence now" : "Next in line to be checked"}</span>}
    </div>
    {seen && <RunNumbers sources={[{name: "the posts", table: topic.posts}, {name: "the dig's data", table: finding?.data}]}
      share={{agree: topic.agree, n: topic.n, label: `Is ${share}% agreeing really different from an even split?`}}/>}
  </article>;
}

/** One dot per person: they start mixed together, then drift to the side they took. */
function Crowd({agree, n}: {agree: number; n: number}) {
  const dots = useMemo(() => {
    const golden = Math.PI * (3 - Math.sqrt(5));
    const gap = Math.min(5.6, 62 / Math.sqrt(Math.max(agree, n - agree, 1)));
    return Array.from({length: n}, (_, i) => {
      const yes = i < agree;
      const k = yes ? i : i - agree;
      const r = gap * Math.sqrt(k + .5), a = k * golden;
      const mix = (i * 0.618034) % 1, mixY = (i * 0.754878) % 1;
      const round = (v: number) => Math.round(v * 10) / 10;
      return {yes, x: round((yes ? 92 : 232) + r * Math.cos(a)), y: round(70 + r * Math.sin(a)),
        sx: round(18 + mix * 284), sy: round(12 + mixY * 116), delay: round(mix * 9) / 10, pace: round(4 + mixY * 4)};
    });
  }, [agree, n]);
  return <svg className={styles.crowd} viewBox="0 0 320 152" role="img" aria-label={`${agree} agree, ${n - agree} disagree`}>
    {dots.map((d, i) => <g key={i} className={styles.seat} style={{"--x": `${d.x}px`, "--y": `${d.y}px`, "--sx": `${d.sx}px`,
      "--sy": `${d.sy}px`, "--delay": `${d.delay}s`, "--pace": `${d.pace}s`} as React.CSSProperties}>
      <circle r={2.9} className={d.yes ? styles.yes : styles.no}/></g>)}
    <text x={92} y={150} textAnchor="middle">agree</text><text x={232} y={150} textAnchor="middle">disagree</text>
  </svg>;
}
