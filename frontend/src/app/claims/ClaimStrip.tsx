"use client";
import {useCallback, useEffect, useRef, useState} from "react";
import {ArrowRight, ChevronLeft, ChevronRight, Layers, MoveHorizontal} from "lucide-react";
import {CLAIMS, TOPIC_LABEL, type Claim} from "./claims";
import styles from "./claims.module.css";

type Mode = "stack" | "drift";

/** The homepage claim strip: one compact section, either a stacked deck you swipe or a row that drifts. */
export default function ClaimStrip({onAsk, disabled = false}: {onAsk: (claim: string) => void; disabled?: boolean}) {
  const [mode, choose] = useState<Mode>("stack");

  return <section className={styles.strip} aria-labelledby="claims-title">
    <div className={styles.head}>
      <div>
        <h2 id="claims-title">Things people say</h2>
        <p>Pick one. Breakpoint checks it against real data.</p>
      </div>
      <div className={styles.modes} role="group" aria-label="How the claims are shown">
        <button type="button" aria-pressed={mode === "stack"} onClick={() => choose("stack")}><Layers size={13}/> Stack</button>
        <button type="button" aria-pressed={mode === "drift"} onClick={() => choose("drift")}><MoveHorizontal size={13}/> Drift</button>
      </div>
    </div>
    {mode === "stack" ? <Deck onAsk={onAsk} disabled={disabled}/> : <Drift onAsk={onAsk} disabled={disabled}/>}
  </section>;
}

function Card({claim, onAsk, disabled, className = "", style, hidden = false}: {
  claim: Claim; onAsk?: (text: string) => void; disabled?: boolean; className?: string;
  style?: React.CSSProperties; hidden?: boolean;
}) {
  const Icon = claim.icon;
  return <button type="button" className={`${styles.card} ${className}`} data-topic={claim.topic} style={style}
    disabled={disabled} tabIndex={hidden ? -1 : 0} aria-hidden={hidden || undefined}
    onClick={() => onAsk?.(claim.text)}>
    <span className={styles.glow} aria-hidden/>
    <span className={styles.cardTop}><span className={styles.icon}><Icon size={17}/></span>{TOPIC_LABEL[claim.topic]}</span>
    <span className={styles.claim}>“{claim.text}”</span>
    <span className={styles.cta}>Is it true? <ArrowRight size={14}/></span>
  </button>;
}

/* ---------------- Stack: one card on top, two peeking behind; swipe, drag or arrow keys ---------------- */

function Deck({onAsk, disabled}: {onAsk: (text: string) => void; disabled: boolean}) {
  const n = CLAIMS.length;
  const [index, setIndex] = useState(0);
  const [left, setLeft] = useState<{i: number; dir: 1 | -1} | null>(null);
  const [drag, setDrag] = useState(0);
  const deckRef = useRef<HTMLDivElement>(null);
  const wheel = useRef(0);
  const gesture = useRef<{fired: boolean; timer: number; last: number; sign: number} | null>(null);
  const pointer = useRef<{x: number; id: number; moved: boolean} | null>(null);
  const indexRef = useRef(0);
  const dragged = useRef(false);

  const go = useCallback((dir: 1 | -1) => {
    const i = indexRef.current;
    const next = (i + dir + n) % n;
    indexRef.current = next;
    setLeft({i, dir});
    setIndex(next);
  }, [n]);

  // Two-finger trackpad swipe: horizontal wheel deltas. Prevent the browser's back/forward swipe while over the deck.
  useEffect(() => {
    const el = deckRef.current;
    if (!el) return;
    // One gesture = one card: a gesture lasts until the wheel events (momentum tail included) stop for 220 ms,
    // and fires at most once. Until it fires, the card follows the fingers with resistance, so it feels heavy.
    const end = () => {
      const g = gesture.current;
      gesture.current = null;
      wheel.current = 0;
      if (g && !g.fired) setDrag(0);           // not far enough: spring back
    };
    const onWheel = (e: WheelEvent) => {
      if (!gesture.current && Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return;
      e.preventDefault();
      const g = gesture.current ?? (gesture.current = {fired: false, timer: 0, last: 0, sign: 0});
      window.clearTimeout(g.timer);
      g.timer = window.setTimeout(end, 220);
      const mag = Math.abs(e.deltaX), sign = Math.sign(e.deltaX);
      // Momentum tails only ever slow down. If the deltas speed up again, or turn around, a new swipe has
      // started inside the old tail: treat it as its own gesture so quick repeated swipes all go through.
      if (g.fired && mag > 6 && (mag > g.last * 1.6 || (sign !== 0 && sign !== g.sign))) {
        g.fired = false;
        wheel.current = 0;
      }
      g.last = mag;
      if (sign !== 0) g.sign = sign;
      if (g.fired) return;                     // the inertia tail of a swipe that already moved a card
      wheel.current += e.deltaX;
      const pull = -wheel.current;
      setDrag(Math.sign(pull) * Math.min(160, Math.abs(pull) * 0.55));
      if (Math.abs(wheel.current) > 120) {
        g.fired = true;
        setDrag(0);
        go(wheel.current > 0 ? 1 : -1);
      }
    };
    el.addEventListener("wheel", onWheel, {passive: false});
    return () => {el.removeEventListener("wheel", onWheel); if (gesture.current) window.clearTimeout(gesture.current.timer);};
  }, [go]);

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    pointer.current = {x: e.clientX, id: e.pointerId, moved: false};
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const p = pointer.current;
    if (!p || p.id !== e.pointerId) return;
    const dx = e.clientX - p.x;
    if (!p.moved && Math.abs(dx) > 6) {p.moved = true; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);}
    if (p.moved) setDrag(Math.sign(dx) * Math.pow(Math.abs(dx), 0.92));   // a little resistance
  };
  const onPointerUp = (e: React.PointerEvent) => {
    const p = pointer.current;
    pointer.current = null;
    if (!p || !p.moved) return;
    const dx = e.clientX - p.x;
    dragged.current = true;
    setDrag(0);
    if (Math.abs(dx) > 90) go(dx < 0 ? 1 : -1);
  };
  // A drag must not also count as a click on the top card.
  const onClickCapture = (e: React.MouseEvent) => {
    if (dragged.current) {dragged.current = false; e.stopPropagation(); e.preventDefault();}
  };

  return <div className={styles.deckWrap}>
    <button type="button" className={styles.nav} aria-label="Previous claim" onClick={() => go(-1)}><ChevronLeft size={18}/></button>
    <div ref={deckRef} className={styles.deck} tabIndex={0} role="region" aria-roledescription="card stack"
      aria-label={`Claim ${index + 1} of ${n}`}
      onKeyDown={e => {if (e.key === "ArrowRight") {e.preventDefault(); go(1);} else if (e.key === "ArrowLeft") {e.preventDefault(); go(-1);}}}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
      onClickCapture={onClickCapture}>
      {CLAIMS.map((claim, i) => {
        const pos = (i - index + n) % n;
        const top = pos === 0;
        let style: React.CSSProperties;
        if (top) {
          style = {transform: `translateX(${drag}px) rotate(${drag / 34}deg)`, zIndex: 30,
            transition: drag ? "transform .08s linear" : undefined};
        } else if (pos <= 2) {
          const tilt = pos === 1 ? -3 : 3.4;
          const shift = pos === 1 ? -14 : 16;
          style = {transform: `translate(${shift}px, ${pos * 15}px) scale(${1 - pos * 0.05}) rotate(${tilt}deg)`, zIndex: 30 - pos};
        } else if (left && left.i === i) {
          style = {transform: `translateX(${left.dir * -125}%) rotate(${left.dir * -14}deg)`, opacity: 0, zIndex: 31,
            transition: "transform .85s cubic-bezier(.3,.7,.2,1), opacity .6s ease .1s"};
        } else {
          style = {transform: "translateY(36px) scale(.84)", opacity: 0, zIndex: 0};
        }
        return <Card key={claim.id} claim={claim} onAsk={top ? onAsk : undefined} disabled={disabled}
          className={top ? styles.topCard : styles.backCard} style={style} hidden={!top}/>;
      })}
    </div>
    <button type="button" className={styles.nav} aria-label="Next claim" onClick={() => go(1)}><ChevronRight size={18}/></button>
    <div className={styles.deckFoot}>
      <span className={styles.count}>{String(index + 1).padStart(2, "0")} <i>/ {n}</i></span>
      <span className={styles.hint}>Swipe with two fingers, drag, or use ← →</span>
    </div>
  </div>;
}

/* ---------------- Drift: a row that moves on its own; hover to stop, scroll to take over ---------------- */

function Drift({onAsk, disabled}: {onAsk: (text: string) => void; disabled: boolean}) {
  const rowRef = useRef<HTMLDivElement>(null);
  const pausedUntil = useRef(0);
  const hovering = useRef(false);

  useEffect(() => {
    const el = rowRef.current;
    if (!el) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0, last = performance.now(), carry = 0;
    const tick = (now: number) => {
      const dt = Math.min(now - last, 250);
      last = now;
      if (!hovering.current && now > pausedUntil.current && !document.hidden) {
        carry += dt * 0.035;                       // ~35 px per second
        const step = Math.floor(carry);
        if (step) {el.scrollLeft += step; carry -= step;}
      }
      const half = el.scrollWidth / 2;
      if (el.scrollLeft >= half) el.scrollLeft -= half;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    const pause = () => {pausedUntil.current = performance.now() + 2500;};
    el.addEventListener("wheel", pause, {passive: true});
    el.addEventListener("pointerdown", pause);
    return () => {cancelAnimationFrame(raf); el.removeEventListener("wheel", pause); el.removeEventListener("pointerdown", pause);};
  }, []);

  return <div className={styles.driftWrap}>
    <div ref={rowRef} className={styles.drift}
      onMouseEnter={() => {hovering.current = true;}} onMouseLeave={() => {hovering.current = false;}}
      onFocus={() => {hovering.current = true;}} onBlur={() => {hovering.current = false;}}>
      {[0, 1].map(copy => CLAIMS.map(claim =>
        <Card key={`${copy}-${claim.id}`} claim={claim} onAsk={onAsk} disabled={disabled}
          className={styles.driftCard} hidden={copy === 1}/>))}
    </div>
  </div>;
}
