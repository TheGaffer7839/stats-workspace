"use client";
import {useMemo} from "react";
import type {DataTable} from "./types";
import styles from "./postCharts.module.css";

const PLATFORM: Record<string, string> = {x: "X", reddit: "Reddit", tiktok: "TikTok", youtube: "YouTube", instagram: "Instagram", threads: "Threads", facebook: "Facebook"};
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const median = (a: number[]) => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const compact = (v: number) => Intl.NumberFormat("en", {notation: "compact", maximumFractionDigits: 1}).format(v);

/** What the posts say, as counts and shares only: by platform, over time, and how much attention each side got. Never text or authors. */
export default function PostCharts({posts}: {posts: DataTable | null}) {
  const view = useMemo(() => {
    if (!posts?.rows.length) return null;
    const c = (name: string) => posts.columns.indexOf(name);
    const [ip, il, it, ilk] = [c("platform"), c("label"), c("posted_at"), c("likes")];
    if (ip < 0 || il < 0) return null;
    const rows = posts.rows.map(r => ({p: String(r[ip] ?? ""), yes: r[il] === "agree", t: it >= 0 ? String(r[it] ?? "") : "", likes: ilk >= 0 ? num(r[ilk]) : 0}));
    const byPlatform = Object.entries(rows.reduce<Record<string, {a: number; d: number}>>((m, r) => {
      (m[r.p] ??= {a: 0, d: 0})[r.yes ? "a" : "d"]++; return m;
    }, {})).sort((x, y) => (y[1].a + y[1].d) - (x[1].a + x[1].d));
    const months = Object.entries(rows.reduce<Record<string, {a: number; d: number}>>((m, r) => {
      const k = r.t.slice(0, 7); if (!/^\d{4}-\d{2}$/.test(k)) return m; (m[k] ??= {a: 0, d: 0})[r.yes ? "a" : "d"]++; return m;
    }, {})).sort(([x], [y]) => x.localeCompare(y)).slice(-12);
    const likes = {a: median(rows.filter(r => r.yes).map(r => r.likes)), d: median(rows.filter(r => !r.yes).map(r => r.likes))};
    return {byPlatform, months, likes, hasLikes: ilk >= 0};
  }, [posts]);
  if (!view) return null;
  const peak = Math.max(1, ...view.months.map(([, v]) => v.a + v.d));
  const likeMax = Math.max(1, view.likes.a, view.likes.d);
  return <section className={styles.charts} aria-label="What the posts say, in numbers">
    <h4>What the posts say <small>counts only · no post text or names</small></h4>
    <div className={styles.grid}>
      <figure>
        <figcaption>Agree vs disagree by platform</figcaption>
        {view.byPlatform.map(([p, v], i) => { const n = v.a + v.d; return <div key={p} className={styles.row} style={{"--i": i} as React.CSSProperties}>
          <span>{PLATFORM[p] ?? p}</span>
          <span className={styles.stack} title={`${v.a} agree, ${v.d} disagree`}><i style={{width: v.a / n * 100 + "%"}}/><u style={{width: v.d / n * 100 + "%"}}/></span>
          <b>{Math.round(v.a / n * 100)}%<small> of {n}</small></b></div>; })}
      </figure>
      {view.months.length > 1 && <figure>
        <figcaption>Posts per month</figcaption>
        <div className={styles.cols}>{view.months.map(([m, v], i) => <span key={m} className={styles.col} title={`${m}: ${v.a} agree, ${v.d} disagree`} style={{"--i": i} as React.CSSProperties}>
          <span className={styles.colBar} style={{height: (v.a + v.d) / peak * 100 + "%"}}><u style={{flex: v.d}}/><i style={{flex: v.a}}/></span>
          <small data-minor={(i % Math.ceil(view.months.length / 4) && i !== view.months.length - 1) || undefined} data-crowd={view.months.length > 7 || undefined}>{m.slice(2).replace("-", "/")}</small></span>)}</div>
      </figure>}
      {view.hasLikes && <figure>
        <figcaption>Typical likes per post (median)</figcaption>
        {(["a", "d"] as const).map((k, i) => <div key={k} className={styles.row} style={{"--i": i} as React.CSSProperties}>
          <span>{k === "a" ? "Agree" : "Disagree"}</span>
          <span className={styles.stack}>{k === "a" ? <i style={{width: view.likes.a / likeMax * 100 + "%"}}/> : <u style={{width: view.likes.d / likeMax * 100 + "%"}}/>}</span>
          <b>{compact(view.likes[k])}</b></div>)}
      </figure>}
    </div>
    <p className={styles.legend}><i/> agree <u/> disagree</p>
  </section>;
}
