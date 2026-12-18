"use client";
import {useState} from "react";
import {ArrowRight,LoaderCircle} from "lucide-react";
import styles from "./advanced.module.css";

/** "how about defensively?", "only weekends", "not too spicy" → one checked change. */
export function FollowUpBox({ onAsk, disabled=false }: { onAsk: (text: string) => Promise<void>; disabled?: boolean }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function ask(value: string) {
    const t = value.trim();
    if (t.length < 2 || busy || disabled) return;
    setBusy(true);
    setError(null);
    try {
      await onAsk(t);
      setText("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not apply that follow-up.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className={styles.follow}>
      <form className={styles.followForm} onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
        <label htmlFor="follow-up" className="sr-only">Follow-up on the same data</label>
        <input id="follow-up" name="followup" autoComplete="off" maxLength={200} disabled={busy || disabled}
               placeholder="Follow up on the same data: “only weekends”, “without Saturday”, “by month”…"
               value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className={styles.followBtn} disabled={busy || disabled || text.trim().length < 2}>
          {busy ? <LoaderCircle size={14} className={styles.spin} /> : null} Ask <ArrowRight size={14} />
        </button>
      </form>
      {error && <div className={styles.err}>{error}</div>}
    </div>
  );
}
