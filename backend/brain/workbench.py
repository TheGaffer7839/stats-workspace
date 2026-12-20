"""The statistics bench: turn what the dig brought back into data rows, then analyse them in Python.

The model only points: which table and columns hold which measure, and which view tests the claim.
Python reads every value, joins the tables, computes, draws the chart, and also works out the other
analyses this same data supports (correlation, trend, gap, spread). Those come back as "explore"
options, already computed, so switching between them needs no new search.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed
import itertools
import math
import re

import numpy as np
import pandas as pd
from scipy import stats as sstats

from . import adjust, charts, recommend
from .tables import number_of, year_of

PLAN = (
    "You set up the data for a statistics program. You never compute or state results. 'tables' are real tables that "
    "were fetched; 'findings' are verified sentences. Choose up to 5 measures from the tables that test the claim, or "
    "that an analyst would relate to it. Give columns by their NUMBER. For each: table, value_column, place_column (what "
    "each row is about: country, team, product, film...; null if none), time_column (null if none); label "
    "(short plain name of the measure, with its subgroup); unit (only if a title or column states it); when: the one "
    "year the whole table describes if it has no time column, else ''. Never choose ranks or row numbers. "
    "Then view, the one that tests the claim best: 'gap' (x and y are the same quantity and unit for two groups, "
    "across many places; if a table already holds the difference itself, give it as x with y null), 'relationship' (x and y are different quantities), 'trend' (x over time; place = whose), "
    "'compare' (a few named places on x), 'rank' (many places on x), or 'none' if no table tests the claim. "
    "x and y are measure ids ('A', 'B'...); y null when unused. places: names exactly as in the table, only those the "
    "claim is about ([] = all). from_year/to_year only if the claim names a period. "
    "If no table tests the claim, use 'evidence' instead: 2 to 12 figures from the findings that measure the SAME "
    "quantity in the SAME unit, by the same method and scope, so a reader can fairly say one is bigger than the other "
    "with no footnote (an average beside a record, or different age groups or methods, are NOT comparable): {finding: number, "
    "thing: what it is about, value: copied exactly, date: str}; give evidence_label and evidence_unit. Leave it empty "
    "if the figures are not comparable. JSON: {\"measures\": [{\"id\": \"A\", \"table\": int, \"value_column\": int, \"place_column\": int|null, "
    "\"time_column\": int|null, \"label\": str, \"unit\": str, \"when\": str}], \"view\": str, \"x\": str, \"y\": str|null, "
    "\"places\": [str], \"from_year\": int|null, \"to_year\": int|null, \"evidence\": [...], \"evidence_label\": str, "
    "\"evidence_unit\": str}.")

MIN_PAIRS = 10          # fewer matched places than this is not a correlation worth showing


class Measure:
    def __init__(self, label: str, unit: str, frame: pd.DataFrame, title: str, url: str, when: int | None, whole: bool = True):
        self.label, self.unit, self.frame, self.title, self.url, self.when, self.whole = label, unit, frame, title, url, when, whole

    @property
    def named(self) -> str:
        return f"{self.label} ({self.unit})" if self.unit and self.unit.lower() not in self.label.lower() else self.label

    def places(self) -> int:
        return self.frame.loc[self.frame.place != "", "key"].nunique()

    def series(self, key: str) -> pd.DataFrame:
        g = self.frame[(self.frame.key == key) & self.frame.year.notna()]
        if g.empty:
            return g
        # Monthly or daily readings become yearly means; a year with far fewer readings is incomplete.
        n = g.groupby("year")["value"].agg(["mean", "count"])
        n = n[n["count"] >= 0.75 * n["count"].median()]
        return pd.DataFrame({"year": n.index.astype(int), "value": n["mean"].to_numpy()})


def _key(name) -> str:
    return " ".join(re.findall(r"\w+", re.sub(r"\[.*?\]|\(.*?\)|[*†‡]", " ", str(name)).casefold()))


def catalogue(pile: dict) -> list[dict]:
    """Every table the dig brought back: whole datasets first, then tables found on pages."""
    out = [{"caption": "", **d} for d in pile.get("datasets") or []]
    for d in pile.get("docs") or []:
        for t in d.get("tables") or []:
            numeric = sum(sum(number_of(c) is not None for c in col) >= 0.6 * len(col) for col in zip(*t["rows"])) if t["rows"] else 0
            if len(t["rows"]) >= 3 and 2 <= len(t["columns"]) <= 30 and numeric:
                out.append({"title": d["title"], "url": d["url"], "caption": t.get("caption") or "",
                            "columns": t["columns"], "rows": t["rows"], "provider": "page"})
    return out[:24]


def _measure(spec: dict, tables: list[dict]) -> Measure | None:
    i = spec.get("table")
    if not isinstance(i, int) or not 0 <= i < len(tables):
        return None
    t = tables[i]
    cols = t["columns"]
    vi, pi, ti = spec.get("value_column"), spec.get("place_column"), spec.get("time_column")
    given = [c for c in (vi, pi, ti) if c is not None]
    if vi is None or len(set(given)) != len(given) or not all(isinstance(c, int) and 0 <= c < len(cols) for c in given):
        return None
    vc = cols[vi]
    when = year_of(str(spec.get("when") or ""))
    if when and str(when) not in f"{t['title']} {t['caption']} {vc}":
        when = None                       # a year the table itself does not state
    rows = []
    for r in t["rows"]:
        if len(r) <= max(x for x in (vi, pi, ti) if x is not None):
            continue
        v = float(r[vi]) if t.get("provider") != "page" else number_of(r[vi])
        place = str(r[pi]).strip() if pi is not None else ""
        year = year_of(str(r[ti])) if ti is not None else when
        if v is None or not math.isfinite(v) or (pi is not None and not _key(place)) or (ti is not None and year is None):
            continue
        rows.append((place, _key(place), year, v))
    if len(rows) < 2:
        return None
    frame = pd.DataFrame(rows, columns=["place", "key", "year", "value"])
    label, unit = str(spec.get("label") or vc).strip()[:80], str(spec.get("unit") or "").strip()[:30]
    if unit and not (unit in "%" or unit.casefold() in f"{t['title']} {t['caption']} {' '.join(cols)}".casefold()):
        unit = ""
    return Measure(label, unit, frame, t["title"], t["url"], when, t.get("provider") != "page")


# ---------------------------------------------------------------- joins

def _snapshot(m: Measure, lo=None, hi=None) -> tuple[pd.DataFrame, int | None]:
    """One value per place: the latest year that still covers almost every place."""
    f = m.frame[m.frame.key != "world"]
    years = f.dropna(subset=["year"])
    if years.empty:
        return f.drop_duplicates("key"), None
    if lo or hi:
        inside = years[(years.year >= (lo or -9999)) & (years.year <= (hi or 9999))]
        years = inside if not inside.empty else years
    cover = years.groupby("year")["key"].nunique()
    year = int(cover[cover >= 0.8 * cover.max()].index.max())
    return years[years.year == year].drop_duplicates("key"), year


def _paired(a: Measure, b: Measure, lo=None, hi=None) -> tuple[pd.DataFrame, str] | None:
    """The two measures side by side for the same places in the same year."""
    if a.frame.year.notna().all() and b.frame.year.notna().all():
        x = a.frame[a.frame.key != "world"].drop_duplicates(["key", "year"])
        y = b.frame[b.frame.key != "world"].drop_duplicates(["key", "year"])
        both = x.merge(y[["key", "year", "value"]], on=["key", "year"], suffixes=("_x", "_y"))
        if lo or hi:
            inside = both[(both.year >= (lo or -9999)) & (both.year <= (hi or 9999))]
            both = inside if not inside.empty else both
        if both.empty:
            return None
        cover = both.groupby("year")["key"].nunique()
        year = int(cover[cover >= 0.8 * cover.max()].index.max())
        both, when = both[both.year == year], str(year)
    elif a.frame.key.is_unique and b.frame.key.is_unique:
        both = a.frame.merge(b.frame[["key", "value"]], on="key", suffixes=("_x", "_y"))
        years = {m.when for m in (a, b)}
        when = str(years.pop()) if len(years) == 1 and None not in years else "year not stated for both"
    else:
        return None
    return both.reset_index(drop=True), when


def _n(v, unit="") -> str:
    v = float(v)
    text = f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.1f}" if abs(v) >= 10 else f"{v:,.2f}"
    return text + ("%" if unit == "%" else f" {unit}" if unit else "")


def _p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def _show(chart: dict, question: str) -> dict:
    try:
        return recommend.recommend(chart, question) or chart
    except Exception:  # noqa: BLE001 - the plain chart stands
        return chart


def _pie(parts: list[tuple[str, float]], of: str) -> dict | None:
    """Counts that make up one whole, as a pie. None unless at least two parts are there to compare."""
    parts = [(k, v) for k, v in parts if v > 0]
    total = sum(v for _, v in parts)
    if len(parts) < 2:
        return None
    slices, at = [], 0.0
    for k, v in parts:
        share = 100 * v / total
        slices.append({"label": k, "value": share, "offset": at, "display": f"{v:g} ({share:.0f}%)"})
        at += share
    return {"kind": "donut", "slices": slices, "why": f"Each slice is a share of all {total:g} {of}."}


HOW_MANY = re.compile(r"\b(most|majority|half|all|few|many|how many)\b(\s+of)?(\s+the)?(\s+[\w'-]+){0,2}?\s+"
                      r"(countries|nations|economies|places|states|cities|regions|counties|provinces)\b", re.I)


def _signs(m: Measure, snap: pd.DataFrame, when: str) -> tuple[str, dict, dict] | None:
    """For a balance, change or difference that can go either way: how many places are on each side of zero."""
    n, above, below = len(snap), int((snap.value > 0).sum()), int((snap.value < 0).sum())
    pie = _pie([("Below zero", below), ("Above zero", above), ("Zero", n - above - below)], "places")
    if n < 12 or not above or not below or not pie:
        return None
    line = f"{m.label} is below zero in {below} of {n} places{when} and above zero in {above}."
    size = pd.DataFrame({"label": ["Below zero", "Above zero"], "v": [below, above]})
    return line, pie, {"kind": "bars", "bars": charts.bars(size, "label", "v"), "why": f"How many of {n} places fall on each side."}


# ---------------------------------------------------------------- analyses
# Each returns {name, label, why, line, findings, chart, data} or None when the data does not support it.

def relationship(a: Measure, b: Measure, question: str, lo=None, hi=None) -> dict | None:
    joined = _paired(a, b, lo, hi)
    if not joined or len(joined[0]) < MIN_PAIRS:
        return None
    df, when = joined
    try:
        out = charts.statistics(df, ["value_x", "value_y"], [a.named, b.named], "place", f"{a.label} vs {b.label}, {when}")
    except ValueError:
        return None
    x, y = df.value_x.astype(float), df.value_y.astype(float)
    r, p = sstats.pearsonr(x, y)
    rho, prho = sstats.spearmanr(x, y)
    size = "strong" if abs(r) >= 0.7 else "moderate" if abs(r) >= 0.4 else "weak" if abs(r) >= 0.2 else "almost no"
    way = f"{size} link" if size == "almost no" else f"{size} {'positive' if r > 0 else 'negative'} link"
    line = f"Across {len(df)} places ({when}), {a.label} and {b.label} show {'a ' if size != 'almost no' else ''}{way} (r = {r:+.2f}, {_p(p)})."
    fit = sstats.linregress(x, y)
    gap = (y - (fit.intercept + fit.slope * x)).abs()
    odd = df.loc[gap.sort_values(ascending=False).index[:3], "place"].tolist()
    found = [line, f"Differences in {a.label} line up with {r * r * 100:.0f}% of the variation in {b.label}.",
             f"Furthest from the pattern: {', '.join(odd)}."]
    if abs(r - rho) >= 0.15:
        found.append(f"By rank the link is {rho:+.2f} ({_p(prho)}), so a few extreme places or a curve shape the straight-line figure.")
    return {"name": "correlation", "label": f"{a.label} vs {b.label}", "why": "Do the two move together across places?",
            "line": line, "findings": found, "chart": _show(out["chart"], question), "strength": abs(r),
            "caveat": "Correlation shows association, not cause.",
            "data": {"columns": ["place", a.named, b.named], "rows": df[["place", "value_x", "value_y"]].values.tolist()}}


def gap(a: Measure, b: Measure, question: str, lo=None, hi=None) -> dict | None:
    joined = _paired(a, b, lo, hi) if a.unit == b.unit else None
    if not joined or len(joined[0]) < 3:
        return None
    df, when = joined
    df = df.assign(gap=df.value_x - df.value_y).sort_values("gap", ascending=False).reset_index(drop=True)
    n, above, below = len(df), int((df.gap > 0).sum()), int((df.gap < 0).sum())
    unit = "points" if a.unit == "%" else a.unit
    line = (f"{a.label} is higher than {b.label} in {above} of {n} places ({when}); "
            f"the average gap is {_n(df.gap.mean(), unit)} and the median is {_n(df.gap.median(), unit)}.")
    found = [line, "Widest: " + ", ".join(f"{r.place} ({_n(r.gap, unit)})" for r in df.head(3).itertuples()) + ".",
             "Narrowest or reversed: " + ", ".join(f"{r.place} ({_n(r.gap, unit)})" for r in df.tail(3).iloc[::-1].itertuples()) + "."]
    if below:
        found.append("Where it is the other way round: " + ", ".join(df[df.gap < 0].place.tail(6).tolist()[::-1]) + ".")
    sides = pd.DataFrame({"label": [a.label, b.label], "v": [df.value_x.median(), df.value_y.median()]})
    sides = sides.sort_values("v", ascending=False, ignore_index=True)
    middle = {"kind": "bars", "bars": [dict(b, display=d) for b, d in zip(charts.bars(sides, "label", "v"), charts.tidy(sides.v))], "why": f"The typical (median) place, across {n} places."}
    if n > 40:
        made = charts.statistics(df, ["gap"], [f"Gap: {a.label} minus {b.label}" + (f" ({unit})" if unit else "")], "place", when)
        chart = _show(made["chart"], question)
    else:
        bars = pd.DataFrame({"label": df.place, "v": df.gap})
        chart = _show(charts.card("bars", f"Gap: {a.label} minus {b.label}", "Average gap", _n(df.gap.mean(), unit),
                                  [("Places", n), ("Higher in", above)], bars=charts.bars(bars, "label", "v"), table=charts.table(bars)), question)
    others = [{k: v for k, v in chart.items() if k not in ("title", "value", "label", "details", "table", "alternatives")},
              *(chart.get("alternatives") or [])]
    extra = [pie] if (pie := _pie([(f"{a.label} higher", above), (f"{b.label} higher", below), ("Equal", n - above - below)],
                                  "places")) else []
    if n > 40:                            # many places: lead with the two sides, then how often each one wins
        base = {k: chart[k] for k in ("title", "value", "label", "details", "table")}
        chart = {**base, "title": f"{a.label} and {b.label}, {when}", "label": "Average gap", "value": _n(df.gap.mean(), unit),
                 **middle, "alternatives": extra + [o for o in others if o["kind"] != "bars"]}
        if extra and HOW_MANY.search(question):            # "Most countries ..." is answered by the split itself
            winner = max(((above, a.label), (below, b.label)))
            chart = {**base, "title": chart["title"], "label": f"{winner[1]} higher in", "value": f"{winner[0]} of {n}", **pie,
                     "alternatives": [middle] + [o for o in others if o["kind"] != "bars"]}
    else:
        chart = {**chart, "alternatives": (chart.get("alternatives") or []) + extra}
    return {"name": "gap", "label": f"Gap between {a.label} and {b.label}", "why": "How big is the difference, and where does it flip?",
            "line": line, "findings": found, "chart": chart,
            "data": {"columns": ["place", a.named, b.named, "gap"], "rows": df[["place", "value_x", "value_y", "gap"]].round(4).values.tolist()}}


def difference(m: Measure, question: str, lo=None, hi=None) -> dict | None:
    """A table that already holds the difference between two groups: count its signs."""
    if not re.search(r"\b(gap|difference|differential|minus)\b", f"{m.title} {m.label}", re.I):
        return None
    snap, year = _snapshot(m, lo, hi)
    if len(snap) < 3:
        return None
    snap = snap.sort_values("value", ascending=False)
    n, above, below = len(snap), int((snap.value > 0).sum()), int((snap.value < 0).sum())
    unit, when = "points" if m.unit == "%" else m.unit, f" ({year})" if year else ""
    line = (f"{m.label} is above zero in {above} of {n} places{when} and below zero in {below}; "
            f"the median is {_n(snap.value.median(), unit)}.")
    found = [line, "Largest: " + ", ".join(f"{r.place} ({_n(r.value, unit)})" for r in snap.head(3).itertuples()) + ".",
             "Smallest: " + ", ".join(f"{r.place} ({_n(r.value, unit)})" for r in snap.tail(3).iloc[::-1].itertuples()) + "."]
    if n > 40:
        chart = charts.statistics(snap, ["value"], [m.named], "place", str(year or "all places"))["chart"]
    else:
        bars = pd.DataFrame({"label": snap.place, "v": snap.value})
        chart = charts.card("bars", m.named + when, "Median", _n(snap.value.median(), unit), [("Places", n), ("Above zero in", above)],
                            bars=charts.bars(bars, "label", "v"), table=charts.table(bars))
    return {"name": "gap", "label": m.label, "why": "How big is the difference, and where does it flip?", "line": line,
            "findings": found, "chart": _show(chart, question),
            "data": {"columns": ["place", "year", m.named], "rows": [[r.place, year or "", float(r.value)] for r in snap.itertuples()]}}


def trend(m: Measure, question: str, places=(), lo=None, hi=None) -> dict | None:
    keys = list(dict.fromkeys(m.frame.key))
    wanted = [k for k in map(_key, places) if k in keys] or (["world"] if "world" in keys else keys if len(keys) == 1 else [])
    lines = []
    for k in wanted[:4]:
        g = m.series(k)
        if not g.empty:
            g = g[(g.year >= (lo or -9999)) & (g.year <= (hi or 9999))]
        if len(g) >= 4 and g.value.nunique() > 1:
            lines.append((m.frame.loc[m.frame.key == k, "place"].iloc[0] or m.label, g))
    if not lines:
        return None
    found, rows = [], []
    for name, g in lines:
        a, b = g.iloc[0], g.iloc[-1]
        fit = sstats.linregress(g.year.astype(float), g.value.astype(float))
        rose = b.value > a.value
        change = f", {(b.value - a.value) / abs(a.value) * 100:+.0f}%" if a.value > 0 and m.unit != "%" and not re.search(r"temperature|°", m.named, re.I) else ""
        found.append(f"{name}: {m.label} went from {_n(a.value, m.unit)} in {int(a.year)} to {_n(b.value, m.unit)} in {int(b.year)}{change}.")
        steady = fit.pvalue < 0.05 and (fit.slope > 0) == rose
        found.append(f"{name}: " + (f"a steady {'rise' if rose else 'fall'} of about {_n(abs(fit.slope), m.unit)} a year on the fitted line (r² {fit.rvalue ** 2:.2f})."
                                    if steady and fit.rvalue ** 2 >= 0.5 else "the path is uneven, so the start and end years matter."))
        peak = g.loc[g.value.idxmax()]
        found.append(f"{name}: the highest year was {int(peak.year)} ({_n(peak.value, m.unit)}).")
        rows += [[name, int(r.year), float(r.value)] for r in g.itertuples()]
    name, g = lines[0]
    made = charts.series(pd.DataFrame({"Year": g.year.astype(int), m.label: g.value.astype(float)}), m.label, m.unit or None, ordered_by="Year")
    if not made:
        return None
    return {"name": "trend", "label": f"{m.label} over time" + (f", {name}" if name != m.label else ""), "why": "Is it rising, falling or flat?",
            "line": found[0], "findings": found, "chart": _show(made["chart"], question),
            "data": {"columns": ["place", "year", m.named], "rows": rows}}


def compare(m: Measure, question: str, places=(), lo=None, hi=None, limit: int = 15, lowest: bool = False) -> dict | None:
    snap, year = _snapshot(m, lo, hi)
    keys = [_key(p) for p in places]
    few = snap[snap.key.isin(keys)] if keys else snap
    if len(few) < 2:
        if keys or len(snap) < 2:
            return None
        few = snap
    total = len(few)
    few = few.sort_values("value", ascending=lowest)
    top, low = few.iloc[0], few.iloc[-1]
    when = f" ({year})" if year else ""
    line = (f"{top.place} has the {'lowest' if lowest else 'highest'} {m.label}{when} at {_n(top.value, m.unit)}, "
            + (f"against {_n(low.value, m.unit)} in {low.place}." if total <= limit else f"of {total} places; the median is {_n(few.value.median(), m.unit)}."))
    found = [line]
    big, small = max(top.value, low.value), min(top.value, low.value)
    if total <= limit and small > 0:
        found.append(f"That is {big / small:.1f} times as much at the top as at the bottom.")
    shown = few.head(limit)
    bars = pd.DataFrame({"label": shown.place.tolist(), "v": shown.value.astype(float).tolist()})
    chart = charts.card("bars", m.named + when, "Lowest" if lowest else "Highest", _n(top.value, m.unit), [("Places compared", total)],
                        bars=charts.bars(bars, "label", "v"), table=charts.table(bars))
    chart = _show(chart, question)
    sides = None if keys else _signs(m, few, when)
    if sides and HOW_MANY.search(question):
        # "Most countries ..." asks how many, not who is first: the split leads and the ranking stays in the rows.
        line, pie, count = sides
        found = [line] + found
        chart = {**{k: v for k, v in chart.items() if k in ("title", "table")}, **pie, "label": "Below zero",
                 "value": f"{int((few.value < 0).sum())} of {total}", "details": [{"label": "Places", "value": str(total)},
                 {"label": "Median", "value": _n(few.value.median(), m.unit)}], "alternatives": [count]}
    return {"name": "compare", "label": f"{m.label}: who is {'lowest' if lowest else 'highest'}", "why": "Put the places side by side.",
            "line": line, "findings": found, "chart": chart,
            "data": {"columns": ["place", "year", m.named], "rows": [[r.place, year or "", float(r.value)] for r in few.itertuples()]}}


def spread(m: Measure, question: str, lo=None, hi=None) -> dict | None:
    snap, year = _snapshot(m, lo, hi)
    if len(snap) < 12 or snap.value.nunique() < 5:
        return None
    made = charts.statistics(snap, ["value"], [m.named], "place", str(year or "all places"))
    q1, q3 = snap.value.quantile([0.25, 0.75])
    out = snap[(snap.value > q3 + 1.5 * (q3 - q1)) | (snap.value < q1 - 1.5 * (q3 - q1))].sort_values("value", ascending=False)
    found = [made["line"]] + ([f"Outliers: {', '.join(f'{r.place} ({_n(r.value, m.unit)})' for r in out.head(5).itertuples())}."] if len(out) else [])
    return {"name": "spread", "label": f"How {m.label} is spread out", "why": "What is typical, and who are the outliers?",
            "line": made["line"], "findings": found, "chart": _show(made["chart"], question),
            "data": {"columns": ["place", m.named], "rows": snap[["place", "value"]].values.tolist()}}


def from_findings(plan: dict, records: list[dict], question: str) -> dict | None:
    """Comparable figures quoted on different pages, as one small table. Each value must be in its own quote."""
    rows, seen = [], set()
    for e in plan.get("evidence") or []:
        n = e.get("finding") if isinstance(e, dict) else None
        if not isinstance(n, int) or not 0 <= n < len(records):
            continue
        r, text, thing = records[n], unescape_numbers(str(e.get("value") or "")).strip(), str(e.get("thing") or "").strip()
        v = number_of(text)
        digits = re.search(r"\d[\d,]*(?:\.\d+)?", text)
        quote = unescape_numbers(str(r.get("supporting_passage") or ""))
        if v is None or not thing or not digits or not re.search(rf"(?<![\d.,]){re.escape(digits.group())}(?![\d]|[.,]\d)", quote) or _key(thing) in seen:
            continue
        seen.add(_key(thing))
        rows.append((thing[:80], str(e.get("date") or ""), v, quote[:300], r["source_url"], r.get("source_title") or r["source_url"]))
    label, unit = str(plan.get("evidence_label") or "Reported figure")[:80], str(plan.get("evidence_unit") or "")[:30]
    # Figures from one page were measured one way; figures from different pages usually were not.
    pages = [r[4] for r in rows]
    best = max(dict.fromkeys(pages), key=pages.count) if pages else None
    rows = [r for r in rows if r[4] == best]
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: -r[2])
    if rows[-1][2] > 0 and rows[0][2] / rows[-1][2] > 10_000:
        return None                       # "19.5 million" beside a bare "7.8": the scales were not read alike
    top, low = rows[0], rows[-1]
    line = f"{label}: {top[0]} {_n(top[2], unit)}, against {_n(low[2], unit)} for {low[0]}."
    bars = pd.DataFrame({"label": [r[0] for r in rows], "v": [r[2] for r in rows]})
    chart = charts.card("bars", label + (f" ({unit})" if unit else ""), "Highest", _n(top[2], unit), [("Figures compared", len(rows))],
                        bars=charts.bars(bars, "label", "v"), table=charts.table(bars))
    return {"name": "compare", "label": label, "why": "Put the reported figures side by side.", "line": line, "findings": [line],
            "chart": _show(chart, question), "caveat": f"The chart shows {len(rows)} figures reported on one page, not a full dataset.",
            "data": {"columns": ["thing", "date", label, "quote", "url"], "rows": [[r[0], r[1], r[2], r[3], r[4]] for r in rows]},
            "sources": list({r[4]: {"title": r[5], "url": r[4]} for r in rows}.values())}


# ---------------------------------------------------------------- bench

def _sized(m: Measure) -> bool:
    """A raw count (people, dollars, tonnes) that mostly follows how big the place is. Two of these
    always correlate, which says nothing."""
    v = _snapshot(m)[0].value
    return len(v) >= MIN_PAIRS and v.median() > 0 and v.max() / v.median() > 50


def _options(ms: list[Measure], question: str, places, lo, hi) -> list[dict]:
    """Every other analysis these measures support, strongest relationships first."""
    out = []
    # Parts of one published chart (shares of one survey question) relate by construction, not as a finding.
    pairs = [r for a, b in itertools.combinations(ms, 2) if a.url != b.url and not (_sized(a) and _sized(b)) and (r := _safe(relationship, a, b, question, lo, hi))]
    # Two halves of the same quantity (women's and men's life expectancy) always correlate; the gap says more.
    pairs = [r for r in pairs if 0.2 <= r["strength"] <= 0.95]
    pairs.sort(key=lambda r: -r["strength"])
    out += pairs[:3]
    for a, b in itertools.combinations(ms, 2):
        words = [set(_key(m.label).split()) for m in (a, b)]
        if a.unit and a.unit == b.unit and len(words[0] & words[1]) >= 0.6 * len(words[0] | words[1]):
            out.append(_safe(gap, a, b, question, lo, hi))
    for m in ms[:3]:
        out += [_safe(trend, m, question, places, lo, hi), _safe(spread, m, question, lo, hi) if m.places() >= 12 else _safe(compare, m, question, places, lo, hi)]
    return [o for o in out if o]


def _safe(fn, *args) -> dict | None:
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - one analysis that cannot run never sinks the others
        return None


@timed("compute")
def build(question: str, item, pile: dict) -> dict | None:
    """{main, explore, measures} or None when nothing the dig found can be computed on."""
    from dig import llm
    tables = catalogue(pile)
    records = sorted(pile.get("records") or [], key=lambda r: {"high": 0, "medium": 1}.get(r.get("relevance"), 2))[:40]
    if not tables and len(records) < 2:
        return None
    plan = llm.ask(PLAN, {
        "claim": question, "reading": getattr(item, "restatement", ""),
        "tables": [{"table": i, "title": t["title"], "caption": t["caption"], "columns": {i: str(c)[:120] for i, c in enumerate(t["columns"][:14])},
                    "row_count": len(t["rows"]), "sample": [[str(c)[:40] for c in r[:14]] for r in (t["rows"][:2] + t["rows"][-1:])]}
                   for i, t in enumerate(tables)],
        "findings": [{"finding": i, "text": r.get("finding"), "values": r.get("values"), "conditions": r.get("conditions")} for i, r in enumerate(records)]},
        1600, 30)
    by_id = {str(s.get("id")): _safe(_measure, s, tables) for s in (plan.get("measures") or [])[:5] if isinstance(s, dict)}
    ms = [m for m in by_id.values() if m]
    x, y = by_id.get(str(plan.get("x"))), by_id.get(str(plan.get("y")))
    places = [str(p) for p in plan.get("places") or []]
    lo, hi = (v if isinstance(v, int) and 1500 < v < 2200 else None for v in (plan.get("from_year"), plan.get("to_year")))
    view, main = plan.get("view"), None
    if view == "gap" and x and y:
        main = _safe(gap, x, y, question, lo, hi)
    elif view == "gap" and x:
        main = _safe(difference, x, question, lo, hi)
        if main is None and HOW_MANY.search(question):     # a balance is a difference under another name
            split = _safe(compare, x, question, places, lo, hi)
            main = split if split and split["chart"]["kind"] == "donut" else None
    elif view == "relationship" and x and y:
        main = _safe(relationship, x, y, question, lo, hi)
    elif view == "trend" and x:
        main = _safe(trend, x, question, places, lo, hi)
    elif view in ("compare", "rank") and x:
        main = _safe(compare, x, question, places, lo, hi, 15, getattr(item, "direction", None) == "lowest")
    used = [m for m in ((x, y) if view in ("gap", "relationship") else (x,)) if m] if main else []
    if main is None:
        main = _safe(from_findings, plan, records, question)
    # A table lifted from a page may mix metrics in its rows, so it is only used when it is the answer itself.
    explore = [o for o in _options([m for m in ms if m.whole or any(m is u for u in used)], question, places, lo, hi) if not main or o["label"] != main["label"]]
    if main is None:
        return None                       # related data alone does not answer the claim
    def same(o):                          # A vs B is the same analysis as B vs A
        return o["name"], frozenset(re.split(r" vs | and ", o["label"].removeprefix("Gap between ")))
    seen, unique = {same(main)}, []
    for o in explore:
        if same(o) not in seen:
            seen.add(same(o))
            unique.append({k: v for k, v in o.items() if k != "strength"})
    main.pop("strength", None)
    main["measured"] = bool(used)         # whole tables, not figures quoted on separate pages
    main.setdefault("sources", list({m.url: {"title": m.title, "url": m.url} for m in used}.values()))
    return {"main": main, "explore": unique[:6]}


def decorate(answer: dict, bench: dict) -> dict:
    """Put the bench's data, chart, analysis and suggestions on an answer."""
    main, explore = bench["main"], bench["explore"]
    cols, rows = main["data"]["columns"], main["data"]["rows"]
    kinds = [main["chart"].get("kind")] + [a.get("kind") for a in main["chart"].get("alternatives") or []]
    offers = [{"kind": "chart", "types": [k for k in dict.fromkeys(kinds) if k]}]
    offers += [{"kind": "analysis", "name": o["name"], "label": o["label"], "why": o["why"], "explore": i} for i, o in enumerate(explore)]
    frame = pd.DataFrame(rows, columns=cols).replace([np.inf, -np.inf], np.nan)
    numeric = next((c for c in reversed(cols) if c != "year" and pd.api.types.is_numeric_dtype(frame[c])), None)
    answer.update(data=main["data"], chart=main["chart"], explore=explore, analysis={"findings": main["findings"], "offers": offers})
    if numeric:
        answer["next"] = {"kind": "rows", "rows_id": adjust.ROWS.put({"frame": frame, "units": {}, "numeric": numeric})}
    if main.get("caveat"):
        answer.setdefault("caveats", []).append(main["caveat"])
    return answer
