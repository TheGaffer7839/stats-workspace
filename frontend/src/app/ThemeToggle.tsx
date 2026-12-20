"use client";
import {useSyncExternalStore} from "react";
import {Moon, Sun} from "lucide-react";
import styles from "./brand.module.css";

type Theme = "dark" | "light";
const KEY = "bp-theme";
const listeners = new Set<() => void>();
const read = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");
function subscribe(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }

/** Header switch between the clean light look and the dark instrument look. The choice is applied before paint by the script in layout.tsx. */
export default function ThemeToggle() {
  const theme = useSyncExternalStore(subscribe, read, () => "light" as Theme);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return <button type="button" className={styles.toggle} aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}
    onClick={() => {
      document.documentElement.dataset.theme = next;
      document.documentElement.classList.toggle("dark", next === "dark");
      try { localStorage.setItem(KEY, next); } catch {}
      listeners.forEach(fn => fn());
    }}>
    {theme === "dark" ? <Sun size={15}/> : <Moon size={15}/>}
  </button>;
}
