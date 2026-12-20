"""The sniffer: one loose-leash worker that runs beside the dig.

While the dig answers a claim, the sniffer collects figures from around the topic, and suggests only
from figures already in hand. The model points at two figures; the sentence about them is worked out here.
It borrows the dig's own search, page reader and dataset tools (package `dig`, see server.py).
"""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from dig import data, llm, tools

BUDGET_USD = 0.03
MAX_SHOWN = 5

ANGLES = (
    "A team is already checking the claim itself. You do not. You sniff around it, on a leash: name neighbouring measures that "
    "can be set beside the claim's own numbers because they run over the same years, places or groups. First ask yourself what "
    "people assume lies behind the claim, and what else in life changed over the same stretch. Give 8: at least 5 measure "
    "something OTHER than the claim's own subject (money, people, technology, rules, habits, health, places) that could "
    "plausibly move with it; the rest are a group or place where the claim may fail, or a moment it may have turned. Each must be "
    "one everyday measure that somebody publishes as a regular table or series, not a research question. No rewordings of the "
    "claim, nothing about the future, nothing in 'done'. If the claim names a place, stay there or compare it with others. "
    "search: 3 to 6 plain words naming the measure plus 'by year', 'by country' or 'statistics'. "
    'JSON: {"angles":[{"angle":str (under 15 words),"measure":str,"search":str}]}')

PICK = (
    "Choose up to 12 results to open, spread over as many angles as possible, most likely to show actual figures on the page: "
    "tables, statistics pages, data-led articles, encyclopedia lists. Prefer these to academic papers. Skip shops, videos, "
    'social posts and login walls. JSON: {"open":[{"n":int,"angle":int}]}.')

READ = (
    "Use ONLY this page. Pull out figures that fit the angle and could be set beside the claim's numbers. Each find: finding (one "
    "plain sentence), measure (a short plain name), unit, place (the country, region or 'world' these figures cover, as the page "
    "shows it; 'many' when the points are different places; 'unknown' when the page does not say), points (2 to 12 of {label: "
    "year, place or group exactly as on the page, value: the number exactly as written}, all the SAME measure so they can be "
    'compared or charted). Never invent. JSON: {"finds":[...]} at most 2, or an empty list when the page has no comparable figures.')

SUGGEST = (
    "Breakpoint takes things people believe and finds where they break. From the numbered finds (real figures already in hand) "
    "write suggestions for what the person could check next, the ones that would make them say 'oh, really?'. For each: assumes = "
    "what most people would guess, starting 'Most people', under 16 words; find = the number of the one find it rests on; a and b = the labels of "
    "the two points in that find that tell the story, copied exactly (earlier or main one first); move = what happens from a to "
    "b: up, down or flat; surprise = 1 to 5, how far that move is from assumes (5 = the opposite of what people think, 1 = as "
    "expected or dull); fit = 1 to 5, how clearly someone who cares about the claim would care about this. question = under 14 "
    "words, plain spoken, one idea, no jargon, no abbreviations; it must not take for granted anything the figures contradict and "
    "must not reword the claim. The figures in the find must be able to answer the question by themselves: ask only about the "
    "measure, the group and the period they cover, never widen a few places into all places, and name a country only when it is "
    "that find's 'place' or one of its labels. Use a different find and a different idea for every suggestion, and nothing like "
    "those in 'already_shown'. Two things moving together is not proof of cause, so never say one caused the other. Be a harsh "
    "judge of surprise and fit. idea = one or two plain words for what is measured; two names for one thing are the same idea. own = true when "
    "the measure is the very quantity the claim talks about, under any name; something that may drive it, follow it or move with it is not own. "
    'JSON: {"suggestions":[{"question":str,"idea":str,"own":bool,"assumes":str,"find":int,"a":str,"b":str,'
    '"move":"up|down|flat","surprise":int,"fit":int}]}, up to 6.')


def norm(s) -> str:
    return re.sub(r"[^a-z0-9%.]+", " ", str(s).lower()).strip()


def plain(n: str) -> str:
    """1,234 -> 1234 and 88,2 -> 88.2"""
    return re.sub(r",(?=\d{3}(?!\d))", "", n).replace(",", ".")


def nums(s) -> set[str]:
    return {plain(n.rstrip(".,")) for n in re.findall(r"\d[\d,.]*", str(s))}


def number(v) -> float | None:
    m = re.search(r"[-\u2212]?\d[\d,.]*", str(v))
    try:
        return float(plain(m.group().rstrip(".,")).replace("\u2212", "-")) if m else None
    except ValueError:
        return None


# ---------------------------------------------------------------- places
SAME = {"uk": "united kingdom", "britain": "united kingdom", "great britain": "united kingdom", "british": "united kingdom",
        "us": "united states", "u.s.": "united states", "usa": "united states", "america": "united states", "american": "united states",
        "americans": "united states", "england": "england", "scotland": "scotland", "wales": "wales", "northern ireland": "northern ireland",
        "europe": "europe", "eu": "european union", "european union": "european union"}
_NAMES: dict[str, str] = {}


def _place_names() -> dict[str, str]:
    if not _NAMES:
        found = dict(SAME)
        try:
            raw = json.loads(tools._cached_get("wb_countries.json", "https://api.worldbank.org/v2/country?format=json&per_page=400"))
            found.update({norm(c["name"].split(",")[0]): norm(c["name"].split(",")[0]) for c in raw[1] if (c.get("region") or {}).get("id") != "NA"})
        except Exception:  # noqa: BLE001 - the short list above still catches the common mix-ups
            return found
        _NAMES.update(found)
    return _NAMES


def places_in(text) -> set[str]:
    raw = str(text)
    low = " " + norm(raw) + " "
    found = {full for name, full in _place_names().items() if len(name) > 2 and f" {name} " in low}
    if re.search(r"\bU\.?S\.?A?\b", raw):           # "US", never the word "us"
        found.add("united states")
    if re.search(r"\b(UK|U\.K\.)", raw):
        found.add("united kingdom")
    if re.search(r"\bEU\b", raw):
        found.add("european union")
    return found


def figures(f: dict, s: dict) -> tuple[dict | None, str]:
    """The change between the two figures the model pointed at, worked out here. (change, reason it was refused)"""
    at = {norm(p["label"]): p for p in f["points"]}
    a, b = at.get(norm(s.get("a"))), at.get(norm(s.get("b")))
    if not a or not b or a is b:
        return None, "its two points are not in the find"
    x, y = number(a["value"]), number(b["value"])
    if x is None or y is None or not x:
        return None, "unreadable figure"
    rel = (y - x) / abs(x)
    move = "flat" if abs(rel) < .05 else "up" if rel > 0 else "down"
    if move != s.get("move"):
        return None, f"says {s.get('move')}, the figures say {move}"
    named = places_in(s.get("question"))
    if not named <= places_in(f"{f.get('place')} " + " ; ".join(str(p["label"]) for p in f["points"])):
        return None, "names a place its figures do not cover"
    over_time = all(re.search(r"(1[89]|20)\d\d", str(p["label"])) for p in (a, b))
    share = "%" in f"{a['value']}{f.get('unit')}" or "percent" in str(f.get("unit")).lower()
    by = f"{abs(y - x):.1f} points" if share else f"{abs(rel) * 100:.0f}%"
    words = "about the same" if move == "flat" else f"{move} {by}" if over_time else f"{by} {'higher' if rel > 0 else 'lower'}"
    return {"a": a, "b": b, "move": move, "change": words, "over_time": over_time}, ""


class Sniff:
    """One claim's sniff. `shown` only ever grows, so nothing a reader has seen disappears."""

    def __init__(self, claim: str):
        self.claim, self.t0 = claim, time.monotonic()
        self.finds: list[dict] = []
        self.shown: list[dict] = []
        self.state = "sniffing"
        self.notes: list[str] = []
        self.budget = tools.Budget(BUDGET_USD)
        self.lock = threading.Lock()

    def note(self, *a) -> None:
        self.notes.append(f"{time.monotonic() - self.t0:.1f}s " + " ".join(map(str, a)))

    def view(self) -> dict:
        with self.lock:
            return {"state": self.state, "finds": len(self.finds), "suggestions": list(self.shown)}

    # ------------------------------------------------------------ collect
    def _read(self, r: dict, ang: dict, batch) -> None:
        doc = batch.result().get(tools.page_key(r["url"]))
        if not doc:
            return
        text, words = doc["text"], tools._words(f"{ang['angle']} {ang.get('measure')} {self.claim}")
        if len(text) > 9000:
            ps = [p for p in text.split("\n") if p.strip()]
            best = sorted(range(len(ps)), key=lambda i: -(len(words & tools._words(ps[i])) + bool(re.search(r"\d", ps[i]))))
            keep, size = set(), 0
            for i in best:
                if size > 9000:
                    break
                keep.add(i)
                size += len(ps[i])
            cut = "\n".join(ps[i] for i in sorted(keep))[:12000]
        else:
            cut = text
        out = llm.ask(READ, {"claim": self.claim, "angle": ang, "page": {"title": doc.get("title"), "url": doc["url"], "text": cut}}, 1200, 30)
        body, have = norm(text), nums(text)

        def beside(p) -> bool:                          # each value must sit beside its own label on the page
            if not isinstance(p, dict) or not norm(p.get("label")) or not nums(p.get("value")) <= have or not nums(p.get("value")):
                return False
            return any(norm(p["value"]) in body[max(0, m.start() - 120): m.end() + 160] for m in re.finditer(re.escape(norm(p["label"])), body))
        for f in (out.get("finds") or [])[:2]:
            if not isinstance(f, dict):
                continue
            pts = [{"label": str(p["label"]), "value": str(p["value"])} for p in f.get("points") or [] if beside(p)][:12]
            if len(pts) >= 2 and len({norm(p["label"]) for p in pts}) == len(pts):
                self._keep({"finding": f.get("finding"), "measure": str(f.get("measure") or ""), "unit": str(f.get("unit") or ""),
                            "place": str(f.get("place") or "unknown"), "points": pts, "title": doc.get("title") or doc["url"], "url": doc["url"]})

    def _keep(self, find: dict) -> None:
        with self.lock:
            self.finds.append(find)

    def _datasets(self, angles: list[dict]) -> None:
        """Whole World Bank / Our World in Data sets for the neighbouring measures, as a few world points."""
        try:
            sets, _ = data.collect("Load these measures, and nothing else: " + "; ".join(str(a.get("measure")) for a in angles), {}, timeout=25)
        except Exception as exc:  # noqa: BLE001 - datasets are a bonus
            return self.note("datasets:", type(exc).__name__)
        for d in sets:
            ys = {str(y)[:4]: float(v) for place, y, v in d["rows"] if place == "World"}
            ks = sorted(ys)
            if len(ks) < 4 or max(abs(v) for v in ys.values()) < .01:
                continue
            pick = sorted({ks[round(i * (len(ks) - 1) / 7)] for i in range(8)})
            pts = [{"label": k, "value": f"{ys[k]:.2f}" if abs(ys[k]) < 100 else f"{ys[k]:,.0f}"} for k in pick]
            self._keep({"finding": f"{d['columns'][2]}, whole world", "measure": d["columns"][2], "unit": "", "place": "world",
                        "points": pts, "title": d["title"], "url": d["url"]})

    # ------------------------------------------------------------ suggest
    def suggest(self) -> None:
        with self.lock:
            have, before = list(self.finds), [{"question": s["question"], "idea": s["idea"]} for s in self.shown]
            used, ideas = {s["source"]["url"] for s in self.shown}, {norm(s["idea"]) for s in self.shown}
        if len(have) < 2 or len(before) >= MAX_SHOWN:
            return
        try:
            out = llm.ask(SUGGEST, {"claim": self.claim, "already_shown": before, "finds": [
                {"n": i, **{k: f[k] for k in ("finding", "measure", "unit", "place", "points")}} for i, f in enumerate(have)]}, 900, 25)
        except llm.DigModelError as exc:
            return self.note("suggest:", exc)
        score = lambda s, k: s[k] if isinstance(s.get(k), int) else 0  # noqa: E731
        ranked = sorted((s for s in out.get("suggestions") or [] if isinstance(s, dict) and s.get("question")),
                        key=lambda s: -(score(s, "surprise") * 2 + score(s, "fit")))
        new = 0
        for s in ranked:
            f = have[s["find"]] if isinstance(s.get("find"), int) and 0 <= s["find"] < len(have) else None
            change, why = figures(f, s) if f else (None, "no find")
            whole = norm(f["place"]) in ("", "world", "many", "unknown", "global") if f else True
            why = why or ("only repeats the claim" if s.get("own") is not False and whole else "same idea as a better one" if norm(s.get("idea")) in ideas
                          else "same source as a better one" if f["url"] in used else "dull" if score(s, "surprise") < 3
                          else "off topic" if score(s, "fit") < 3 else "enough for now" if new == 3 else "")
            if why:
                self.note("dropped,", why, "|", s["question"])
                continue
            used.add(f["url"])
            ideas.add(norm(s.get("idea")))
            new += 1
            with self.lock:
                if len(self.shown) < MAX_SHOWN:
                    self.shown.append({"question": str(s["question"])[:200], "idea": str(s.get("idea") or ""),
                                       "assumes": str(s.get("assumes") or "")[:200], **change,
                                       "measure": f["measure"], "unit": f["unit"], "place": f["place"],
                                       "points": [{**p, "n": number(p["value"])} for p in f["points"] if number(p["value"]) is not None],
                                       "source": {"title": f["title"], "url": f["url"]}})

    # ------------------------------------------------------------ run
    def run(self) -> None:
        done, opened, seen = [], set(), 0
        try:
            for round_no in (1, 2):
                angles = [a for a in llm.ask(ANGLES, {"claim": self.claim, "done": done}, 900, 25).get("angles") or []
                          if isinstance(a, dict) and a.get("search") and a.get("angle")][:8]
                done += [a["angle"] for a in angles]
                if round_no == 1:
                    threading.Thread(target=self._datasets, args=(angles,), daemon=True).start()
                with ThreadPoolExecutor(3) as pool:
                    jobs = [pool.submit(tools.search_web, [a["search"] for a in g], "published figures by year, place or group", self.budget)
                            for g in (angles[:3], angles[3:6], angles[6:]) if g]
                    found = [r for j in jobs for r in j.result()[0]]
                found = [r for r in found if r.get("url") and tools.page_key(r["url"]) not in opened][:45]
                picked = llm.ask(PICK, {"claim": self.claim, "angles": [{"angle": i, "what": a["angle"]} for i, a in enumerate(angles)],
                                        "results": [{"n": i, "title": str(r.get("title"))[:140], "url": r["url"][:150],
                                                     "snippet": str(r.get("snippet") or "")[:220]} for i, r in enumerate(found)]}, 300, 20)
                want = []
                for c in (picked.get("open") or [])[:12]:
                    n, a = (c.get("n"), c.get("angle")) if isinstance(c, dict) else (None, None)
                    if isinstance(n, int) and 0 <= n < len(found) and isinstance(a, int) and 0 <= a < len(angles):
                        key = tools.page_key(found[n]["url"])
                        if key not in opened:
                            opened.add(key)
                            want.append((found[n], angles[a]))
                if not want:
                    continue
                with ThreadPoolExecutor(14) as pool:
                    batch = pool.submit(tools.extract, [r["url"] for r, _ in want], "figures by year, place or group", self.budget)
                    for j in as_completed([pool.submit(self._read, r, a, batch) for r, a in want]):
                        if j.exception():
                            self.note("page:", type(j.exception()).__name__)
                        if len(self.finds) - seen >= 3:
                            seen = len(self.finds)
                            self.suggest()
                if len(self.finds) > seen:
                    seen = len(self.finds)
                    self.suggest()
                if len(self.shown) >= MAX_SHOWN:
                    break
        except Exception as exc:  # noqa: BLE001 - a failed sniff never disturbs the answer
            self.note("stopped:", type(exc).__name__, str(exc)[:160])
        with self.lock:
            self.state = "done"
        self.note(f"done: {len(self.finds)} finds, {len(self.shown)} shown, ${self.budget.spent:.4f}")
