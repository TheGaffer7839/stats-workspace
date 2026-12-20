import {ArrowUpRight} from "lucide-react";
import styles from "./sourceChips.module.css";

export interface ChipSource {name: string; url?: string | null}
const safe = (u?: string | null) => { try { const x = new URL(String(u)); return /^https?:$/.test(x.protocol) && !x.username ? x.href : null; } catch { return null; } };
const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

/** Sources as a row of chips: a lettered mark, the site and the title, each one tap from the page. */
export default function SourceChips({sources, label = "Sources"}: {sources: ChipSource[]; label?: string}) {
  const seen = new Set<string>();
  const list = sources.filter(s => s.name && !seen.has(s.url ?? s.name) && seen.add(s.url ?? s.name));
  if (!list.length) return null;
  return <div className={styles.wrap}>
    <span className={styles.label}>{label} <b>{list.length}</b></span>
    <ul className={styles.chips}>{list.map((s, i) => {
      const href = safe(s.url);
      const site = href ? host(href) : "";
      const body = <><span className={styles.mark} aria-hidden>{(site || s.name).charAt(0).toUpperCase()}</span>
        <span className={styles.text}><b>{s.name}</b>{site && <small>{site}</small>}</span>
        {href && <ArrowUpRight size={12} className={styles.arrow}/>}</>;
      return <li key={i} style={{"--i": i} as React.CSSProperties}>
        {href ? <a href={href} target="_blank" rel="noreferrer" title={s.name}>{body}</a> : <span title={s.name}>{body}</span>}</li>;
    })}</ul>
  </div>;
}
