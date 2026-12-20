"use client";
import {useEffect, useState} from "react";
import Link from "next/link";
import {ArrowUpRight} from "lucide-react";
import styles from "./heroTicker.module.css";
import type {LiveFeed, Verdict} from "./types";

const VERDICT: Record<Verdict, string> = {
  supported: "Evidence backs it", contradicted: "Evidence goes against it", mixed: "Evidence is mixed", inconclusive: "Not settled yet",
};

/** Landing hero instrument: the real live-investigation numbers, read from the saved snapshot (never starts a check). */
export default function HeroTicker() {
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  useEffect(() => {
    let alive = true;
    fetch("/api/live?snapshot=1", {cache: "no-store"}).then(r => r.ok ? r.json() : null)
      .then((f: LiveFeed | null) => { if (alive && f?.topics?.length) setFeed(f); }).catch(() => {});
    return () => { alive = false; };
  }, []);
  const topics = feed?.topics.filter(t => t.n > 0).slice(0, 3) ?? [];
  return <div className={styles.panel} aria-label="Live investigation readings">
    <div className={styles.head}><span className="bp-live-dot" aria-hidden/> <b>LIVE</b> What people are arguing about right now
      {feed?.updated && <span className={styles.time}>{new Date(feed.updated).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"})}</span>}</div>
    <div className={styles.rows}>
      {topics.length === 0 ? [0, 1].map(i => <div key={i} className={styles.row + " " + styles.loading + " bp-scan"}><span/><span/></div>)
        : topics.map(t => {
          const share = Math.round(t.agree / t.n * 100);
          const v = t.finding?.verdict;
          return <Link key={t.claim} prefetch={false} href={{pathname: "/live", query: {claim: t.claim}}} className={styles.row} data-verdict={v ?? "checking"}>
            <span className={styles.topic}>{t.topic}</span>
            <span className={styles.bar} aria-hidden><i style={{width: share + "%"}}/></span>
            <span className={styles.num}>{share}<small>%</small></span>
            <span className={styles.n}>n={t.n}</span>
            <span className={styles.verdict}>{v ? VERDICT[v] : "Checking"} <ArrowUpRight size={13}/></span>
          </Link>;
        })}
    </div>
  </div>;
}
