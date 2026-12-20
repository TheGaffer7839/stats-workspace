"""Breakpoint's own analysis: look at the data already in hand, work out what kind of data it is, offer the tests that
fit, and run one when asked. Python computes every number; nothing here calls a model.

Data comes in as a plain table {columns, rows}. Each analysis says how far its data can be trusted:
  solid    - enough data for the test to mean something
  thin     - the test runs, but read it with care (few points or few per group)
  too_few  - the test cannot say anything yet; the plain maths still runs where it can
Thin data is never refused outright: two points still give a change and a ratio, and the answer says what more data would add.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

# Columns that describe where a value came from, never something to analyse.
META = {"post", "source", "quote", "url", "low", "high", "raw_value", "unit", "title", "text", "author", "link", "id"}
TIME_NAMES = re.compile(r"^(year|date|day|month|week|season|period|time|when|posted_at|quarter)$", re.I)
TOTAL_NAMES = re.compile(r"^(total|all|world|overall|sum|everyone)$", re.I)
MAX_OFFERS = 6

# How much data each kind of test needs: (fewest to run at all, enough to call it solid).
NEED = {
    "trend": (3, 8), "change": (2, 2), "breakpoint": (6, 12), "two_groups": (2, 8), "many_groups": (2, 5),
    "relationship": (4, 10), "split": (10, 30), "even_split": (10, 30), "share": (5, 30), "shape": (8, 20),
    "benford": (50, 300),
}


# ------------------------------------------------------------------ reading the table
def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = str(v).strip().lower().replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("%", "")
    m = re.fullmatch(r"-?\d+(\.\d+)?", s)
    return float(s) if m else None


def _when(v) -> float | None:
    """A year, a date or a month as a number of years (2024.5 for mid 2024)."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and 1000 <= v <= 2200:
        return float(v)
    s = str(v).strip()
    if re.fullmatch(r"\d{4}", s) and 1000 <= int(s) <= 2200:
        return float(s)
    t = pd.to_datetime(s, errors="coerce", utc=True)
    if pd.isna(t):
        m = re.search(r"\b(1[5-9]\d\d|2[01]\d\d)\b", s)
        return float(m.group(1)) if m else None
    return t.year + (t.dayofyear - 1) / 365.25


@dataclass
class Table:
    df: pd.DataFrame
    time: str | None = None
    numeric: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    unit: str = ""
    records: bool = False


def read(table: dict) -> Table:
    cols = [str(c) for c in table.get("columns") or []]
    rows = [r for r in table.get("rows") or [] if isinstance(r, (list, tuple)) and len(r) == len(cols)]
    df = pd.DataFrame(rows, columns=cols)
    units = df["unit"].dropna().astype(str).unique() if "unit" in df else []
    t = Table(df=df, unit=str(units[0]) if len(units) == 1 else "", records=bool(table.get("records")))
    for c in cols:
        if c.lower() in META or df[c].isna().all():
            continue
        vals = df[c].dropna()
        if TIME_NAMES.match(c) and vals.map(_when).notna().mean() >= 0.8:
            if t.time is None:
                t.time = c
            continue
        nums = vals.map(_num)
        if len(vals) and nums.notna().mean() >= 0.8:
            t.numeric.append(c)
        elif 1 < vals.astype(str).nunique() <= max(12, len(vals) // 2) or vals.astype(str).nunique() == 1 == len(vals):
            t.groups.append(c)
    return t


def col(t: Table, c: str) -> pd.Series:
    return t.df[c].map(_num).astype(float)


# ------------------------------------------------------------------ sufficiency
def enough(kind: str, n: int) -> tuple[str, str]:
    least, solid = NEED[kind]
    if n < least:
        return "too_few", f"Only {n}; this needs at least {least} to say anything."
    if n < solid:
        return "thin", f"{n} is enough to run, but thin: read it with care. {solid} or more would make it firm."
    return "solid", f"{n} is enough."


def fmt(x: float, d: int = 3) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    if x != 0 and abs(x) < 10 ** -d:
        return f"{x:.2g}"
    if abs(x) >= 1e6:
        return f"{x:,.0f}"
    return f"{x:,.{d}f}".rstrip("0").rstrip(".") if d else f"{x:,.0f}"


def yr(x: float) -> str:
    return str(int(round(x))) if abs(x - round(x)) < 0.05 else f"{x:.1f}"


def pv(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def strength(p: float) -> str:
    return ("very unlikely to be chance" if p < 0.01 else "unlikely to be chance" if p < 0.05
            else "could easily be chance")


# ------------------------------------------------------------------ offers
def offers(table: dict) -> dict:
    """Every analysis that fits the data in hand, best first, each with how far its data can be trusted."""
    t = read(table)
    out: list[dict] = []

    def add(id_: str, kind: str, label: str, why: str, n: int, need: str):
        status, note = enough(need, n)
        out.append({"id": id_, "kind": kind, "label": label, "why": why, "n": n, "data": status, "data_note": note})

    # Records (posts, sales, events) repeat the same time many times; a series has about one value per time and thing.
    per_time = len(t.df) / max(1, t.df[t.time].nunique() * max(1, len(list(_series(t, t.numeric[0]))))) if t.time and t.numeric else 0
    records = t.records or per_time > 1.5
    for v in t.numeric:
        if t.time and not records:
            for g, sub in _series(t, v):
                n = int(sub["y"].notna().sum())
                tag = f" for {g}" if g else ""
                add(f"change|{v}|{g}", "over time", f"How much did it change{tag}?",
                    "Change from first to last, yearly growth rate, doubling or halving time.", n, "change")
                add(f"trend|{v}|{g}", "over time", f"Is it really rising or falling{tag}, or just noise?",
                    "A line through the points and a rank trend test (Kendall).", n, "trend")
                add(f"breakpoint|{v}|{g}", "over time", f"Where did the trend break{tag}?",
                    "Finds the point where the line changed most, then compares before and after.", n, "breakpoint")
        for g in t.groups:
            sizes = t.df.groupby(g)[v].apply(lambda s: s.map(_num).notna().sum())
            k = int((sizes > 0).sum())
            if k == 2:
                a, b = [short(x) for x in sizes[sizes > 0].index[:2]]
                single = int(sizes.min()) == 1
                add(f"two_groups|{v}|{g}", "comparing groups",
                    f"How far apart are {a} and {b}?" if single else f"Do {a} and {b} really differ in {short(v)}?",
                    "One figure each: the gap and the ratio. More figures would allow a test." if single
                    else "Welch t-test, or Mann-Whitney when the values are lopsided, plus how big the gap is.",
                    max(2, int(sizes.min())) if single else int(sizes.min()), "two_groups")
            elif 3 <= k <= 12 and sizes.max() >= 2:
                add(f"many_groups|{v}|{g}", "comparing groups", f"Does {v} really differ across {g}?",
                    "ANOVA, or Kruskal-Wallis when the values are lopsided.", int(sizes[sizes > 0].min()), "many_groups")
        n = int(col(t, v).notna().sum())
        if n >= NEED["shape"][0]:
            add(f"shape|{v}", "spread", f"What does the spread of {v} look like?",
                "Middle, spread, skew, outliers and a normality check (Shapiro-Wilk).", n, "shape")
        x = col(t, v)
        pos = x[x > 0]
        if len(pos) >= 20 and pos.max() / max(pos.min(), 1e-12) >= 100:
            add(f"benford|{v}", "split", f"Do the {v} figures look natural? (Benford's law)",
                "In natural lists about 30% of numbers start with 1; made-up or massaged ones often don't.", len(pos), "benford")
    for i, a in enumerate(t.numeric):
        for b in t.numeric[i + 1:]:
            n = int((col(t, a).notna() & col(t, b).notna()).sum())
            add(f"relationship|{a}|{b}", "relationship", f"Do {a} and {b} move together?",
                "Pearson and Spearman correlation and a fitted line. Moving together is not proof of cause.", n, "relationship")
    for i, a in enumerate(t.groups):
        n = int(t.df[a].notna().sum())
        if t.df[a].nunique() >= 2 and not t.numeric:
            add(f"even_split|{a}", "split", f"Is the split across {a} really uneven?",
                "Chi-square and G-square against an even split.", n, "even_split")
        for b in t.groups[i + 1:]:
            n = int((t.df[a].notna() & t.df[b].notna()).sum())
            lv = sorted(t.df[b].dropna().astype(str).unique())
            what = "/".join(lv) if len(lv) == 2 else b
            add(f"split|{a}|{b}", "split", f"Does the {what} split differ by {a}?",
                "Chi-square and G-square on the counts, Fisher's exact test when they are small.", n, "split")
    if t.time:
        for g in t.groups:
            if t.df[g].nunique() == 2:
                n = int(t.df[[t.time, g]].dropna().shape[0])
                lv = sorted(t.df[g].dropna().astype(str).unique())
                add(f"share_trend|{g}", "over time", f"Is the {'/'.join(lv)} share shifting over time?",
                    "The share for each period and a trend test on it.", n, "trend")
    order = {"solid": 0, "thin": 1, "too_few": 2}
    usable = [o for o in out if o["data"] != "too_few"] or sorted(out, key=lambda o: o["n"], reverse=True)[:1]
    usable.sort(key=lambda o: order[o["data"]])
    picked, kinds, seen = [], {}, set()
    for o in usable:  # round-robin over kinds of test, so one kind can't crowd out the rest
        o["_r"] = kinds.get(o["id"].split("|")[0], 0)
        kinds[o["id"].split("|")[0]] = o["_r"] + 1
    for o in sorted(usable, key=lambda o: (o["_r"], order[o["data"]])):
        if o["label"] not in seen:
            seen.add(o["label"])
            picked.append({k: v for k, v in o.items() if k != "_r"})
    return {"columns": {"time": t.time, "numbers": t.numeric, "groups": t.groups}, "offers": picked[:MAX_OFFERS]}


def short(x, n: int = 48) -> str:
    x = str(x)
    return x if len(x) <= n else x[:n - 1].rstrip() + "…"


def _series(t: Table, v: str):
    """(name, frame of x/y) for each thing measured over time; one unnamed series when there is no grouping."""
    base = pd.DataFrame({"x": t.df[t.time].map(_when), "y": col(t, v)})
    things = [g for g in t.groups if g.lower() in ("thing", "series", "country", "place", "name")] or t.groups[:1]
    if things and t.df[things[0]].nunique() > 1:
        for name, idx in t.df.groupby(things[0]).groups.items():
            sub = base.loc[idx].dropna().groupby("x", as_index=False)["y"].mean().sort_values("x")
            yield str(name), sub
    else:
        yield "", base.dropna().groupby("x", as_index=False)["y"].mean().sort_values("x")


# ------------------------------------------------------------------ running one
def run(table: dict, offer_id: str) -> dict:
    t = read(table)
    kind, *args = offer_id.split("|")
    fn = RUNNERS.get(kind)
    if not fn:
        return {"ok": False, "sentence": "Breakpoint doesn't know that analysis."}
    try:
        res = fn(t, *args)
    except Exception as exc:  # noqa: BLE001 - a failed analysis is reported, never raised
        return {"ok": False, "sentence": f"That analysis could not run on this data ({type(exc).__name__})."}
    res.setdefault("ok", True)
    return res


def _result(kind, n, steps, sentence, data=None, numbers=None, chart=None, note=None):
    status, plain = enough(kind, n)
    if data and data != status and not note:
        note = "Some parts rest on very few values, so read it with care." if data == "thin" else plain
    return {"steps": steps, "sentence": sentence, "data": data or status, "data_note": note or plain,
            "numbers": numbers or {}, "chart": chart}


def _pick_series(t: Table, v: str, g: str) -> pd.DataFrame:
    for name, sub in _series(t, v):
        if name == g:
            return sub
    raise ValueError("series not found")


def r_change(t, v, g=""):
    s = _pick_series(t, v, g)
    if len(s) < 2:
        return _result("change", len(s), [], "There is only one point, so there is no change to measure yet.")
    (x0, y0), (x1, y1) = s.iloc[0][["x", "y"]], s.iloc[-1][["x", "y"]]
    span = x1 - x0
    steps = [f"First: {fmt(y0)} in {yr(x0)}", f"Last: {fmt(y1)} in {yr(x1)}",
             f"Change: {fmt(y1 - y0)} ({fmt((y1 - y0) / abs(y0) * 100, 1)}%)" if y0 else f"Change: {fmt(y1 - y0)}"]
    nums = {"first": y0, "last": y1, "change": y1 - y0}
    sentence = f"From {yr(x0)} to {yr(x1)} it went from {fmt(y0)} to {fmt(y1)}"
    if y0 > 0 and y1 > 0 and span > 0:
        cagr = (y1 / y0) ** (1 / span) - 1
        nums["yearly_rate"] = cagr
        steps.append(f"Yearly growth rate: ({fmt(y1)} / {fmt(y0)})^(1/{fmt(span, 1)}) - 1 = {fmt(cagr * 100, 2)}% a year")
        if abs(cagr) > 1e-9:
            years = math.log(2 if cagr > 0 else 0.5) / math.log(1 + cagr)
            nums["doubling_years"] = years
            steps.append(f"At that rate it {'doubles' if cagr > 0 else 'halves'} every {fmt(years, 1)} years")
            sentence += f", about {fmt(abs(cagr) * 100, 1)}% a year {'up' if cagr > 0 else 'down'}; at that pace it {'doubles' if cagr > 0 else 'halves'} every {fmt(years, 1)} years"
        idx = (s["y"] / y0 * 100).round(1).tolist()
        steps.append("Indexed to 100 at the start: " + ", ".join(fmt(i, 1) for i in idx[:12]))
    return _result("change", len(s), steps, sentence + ".", numbers=nums,
                   chart={"kind": "line", "x": s["x"].tolist(), "y": s["y"].tolist()})


def r_trend(t, v, g=""):
    s = _pick_series(t, v, g)
    n = len(s)
    if n < 3:
        return _result("trend", n, [], f"Only {n} points; a trend needs at least 3. The change between them is all we can say.")
    lr = stats.linregress(s["x"], s["y"])
    tau = stats.kendalltau(s["x"], s["y"])
    steps = [f"{n} points from {yr(s['x'].min())} to {yr(s['x'].max())}",
             f"Fitted line: slope {fmt(lr.slope)} per year, R² = {fmt(lr.rvalue ** 2)}", f"Line test: {pv(lr.pvalue)}",
             f"Kendall rank trend: tau = {fmt(tau.statistic)}, {pv(tau.pvalue)}"]
    way = "rising" if lr.slope > 0 else "falling"
    p = max(lr.pvalue, tau.pvalue)
    sentence = (f"It is {way} by about {fmt(abs(lr.slope))} a year, and that is {strength(p)} ({pv(p)})." if p < 0.05
                else f"It looks {way}, but with these {n} points that {strength(p)} ({pv(p)}).")
    fit = (lr.intercept + lr.slope * s["x"]).tolist()
    return _result("trend", n, steps, sentence, numbers={"slope": lr.slope, "r2": lr.rvalue ** 2, "p": p},
                   chart={"kind": "line", "x": s["x"].tolist(), "y": s["y"].tolist(), "fit": fit})


def r_breakpoint(t, v, g=""):
    s = _pick_series(t, v, g)
    n = len(s)
    if n < 6:
        return _result("breakpoint", n, [], f"Only {n} points; finding a break needs at least 6 (3 on each side).")
    x, y = s["x"].to_numpy(), s["y"].to_numpy()

    def sse(xs, ys):
        if len(xs) < 2:
            return 0.0
        b = np.polyfit(xs, ys, 1)
        return float(((ys - np.polyval(b, xs)) ** 2).sum())
    whole = sse(x, y)
    best = min(range(3, n - 2), key=lambda k: sse(x[:k], y[:k]) + sse(x[k:], y[k:]))
    split = sse(x[:best], y[:best]) + sse(x[best:], y[best:])
    df2 = n - 4
    f = ((whole - split) / 2) / (split / df2) if split > 0 and df2 > 0 else float("inf")
    p = float(stats.f.sf(f, 2, df2)) if math.isfinite(f) else 0.0
    before, after = y[:best], y[best:]
    w = stats.ttest_ind(before, after, equal_var=False)
    sb, sa = np.polyfit(x[:best], before, 1)[0], np.polyfit(x[best:], after, 1)[0]
    at = yr(x[best])
    steps = [f"Tried every split point; the best is at {at}",
             f"Error with one line: {fmt(whole)}; with two lines: {fmt(split)}",
             f"Chow test: F = {fmt(f)}, {pv(p)}",
             f"Slope before: {fmt(sb)} a year; after: {fmt(sa)} a year",
             f"Average before {fmt(before.mean())} vs after {fmt(after.mean())} (Welch t, {pv(w.pvalue)})"]
    sentence = (f"The trend breaks around {at}: from {fmt(sb)} a year before to {fmt(sa)} a year after, a break that is {strength(p)} ({pv(p)})."
                if p < 0.05 else f"The likeliest break is around {at}, but with {n} points it {strength(p)} ({pv(p)}).")
    return _result("breakpoint", n, steps, sentence, numbers={"at": float(x[best]), "p": p, "slope_before": sb, "slope_after": sa},
                   chart={"kind": "line", "x": x.tolist(), "y": y.tolist(), "break": float(x[best])})


def _groups(t, v, g):
    d = pd.DataFrame({"g": t.df[g].astype(str), "y": col(t, v)}).dropna()
    return {k: s["y"].to_numpy() for k, s in d.groupby("g")}


def _lopsided(*samples) -> bool:
    return any(len(s) >= 8 and stats.shapiro(s).pvalue < 0.05 for s in samples if np.ptp(s) > 0)


def r_two_groups(t, v, g):
    (na, a), (nb, b) = list(_groups(t, v, g).items())[:2]
    n = min(len(a), len(b))
    steps = [f"{na}: {len(a)} values, average {fmt(a.mean())}, middle {fmt(np.median(a))}",
             f"{nb}: {len(b)} values, average {fmt(b.mean())}, middle {fmt(np.median(b))}"]
    if n < 2:
        ratio = a.mean() / b.mean() if b.mean() else float("nan")
        return _result("two_groups", 2, steps + [f"Gap: {fmt(a.mean() - b.mean())}", f"Ratio: {fmt(ratio)} times"],
                       f"{na} is {fmt(a.mean())} and {nb} is {fmt(b.mean())}, {fmt(ratio)} times as much. "
                       "With one figure each this is the gap, not a test.", data="thin")
    lop = _lopsided(a, b)
    if lop:
        r = stats.mannwhitneyu(a, b)
        eff = 1 - 2 * r.statistic / (len(a) * len(b))
        steps += ["Values are lopsided, so Mann-Whitney (ranks) is used", f"U = {fmt(r.statistic)}, {pv(r.pvalue)}",
                  f"Rank-biserial effect: {fmt(eff)}"]
        p = r.pvalue
    else:
        r = stats.ttest_ind(a, b, equal_var=False)
        sd = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2) if n > 1 else float("nan")
        eff = (a.mean() - b.mean()) / sd if sd else float("nan")
        steps += [f"Welch t-test: t = {fmt(r.statistic)}, {pv(r.pvalue)}", f"Effect size (Cohen's d): {fmt(eff)}"]
        p = r.pvalue
    hi, lo = (na, nb) if np.median(a) >= np.median(b) else (nb, na)
    sentence = (f"{hi} is higher than {lo}, and the gap is {strength(p)} ({pv(p)})." if p < 0.05
                else f"{hi} looks higher than {lo}, but the gap {strength(p)} ({pv(p)}).")
    return _result("two_groups", n, steps, sentence, numbers={"p": p, "effect": eff},
                   chart={"kind": "box", "groups": {na: a.tolist(), nb: b.tolist()}})


def r_many_groups(t, v, g):
    gs = {k: s for k, s in _groups(t, v, g).items() if len(s)}
    n = min(len(s) for s in gs.values())
    steps = [f"{k}: {len(s)} values, average {fmt(s.mean())}" for k, s in list(gs.items())[:12]]
    usable = [s for s in gs.values() if len(s) >= 2]
    if len(usable) < 2:
        return _result("many_groups", n, steps, "Most groups have a single value, so the gaps can be read but not tested.")
    if _lopsided(*usable):
        r = stats.kruskal(*usable)
        steps.append(f"Values are lopsided, so Kruskal-Wallis: H = {fmt(r.statistic)}, {pv(r.pvalue)}")
    else:
        r = stats.f_oneway(*usable)
        steps.append(f"One-way ANOVA: F = {fmt(r.statistic)}, {pv(r.pvalue)}")
    top = max(gs, key=lambda k: gs[k].mean())
    sentence = (f"The groups really differ ({pv(r.pvalue)}); {top} is highest." if r.pvalue < 0.05
                else f"The groups look different, but that {strength(r.pvalue)} ({pv(r.pvalue)}).")
    return _result("many_groups", n, steps, sentence, numbers={"p": r.pvalue},
                   chart={"kind": "box", "groups": {k: s.tolist() for k, s in gs.items()}})


def r_relationship(t, a, b):
    d = pd.DataFrame({"a": col(t, a), "b": col(t, b)}).dropna()
    n = len(d)
    if n < 3:
        return _result("relationship", n, [], f"Only {n} pairs; a relationship needs at least 4.")
    pr, sr = stats.pearsonr(d["a"], d["b"]), stats.spearmanr(d["a"], d["b"])
    lr = stats.linregress(d["a"], d["b"])
    steps = [f"{n} pairs", f"Pearson r = {fmt(pr.statistic)}, {pv(pr.pvalue)}", f"Spearman rho = {fmt(sr.statistic)}, {pv(sr.pvalue)}",
             f"Fitted line: each 1 more {a} goes with {fmt(lr.slope)} more {b}"]
    nums = {"r": pr.statistic, "p": pr.pvalue, "slope": lr.slope}
    if (d > 0).all().all() and n >= 4:
        e = stats.linregress(np.log(d["a"]), np.log(d["b"])).slope
        nums["elasticity"] = e
        steps.append(f"Elasticity: 1% more {a} goes with {fmt(e, 2)}% more {b}")
    p = max(pr.pvalue, sr.pvalue)
    way = "together" if pr.statistic > 0 else "in opposite directions"
    sentence = (f"{a} and {b} move {way} (r = {fmt(pr.statistic, 2)}), {strength(p)}. That is not proof one causes the other."
                if p < 0.05 else f"Any link between {a} and {b} {strength(p)} ({pv(p)}).")
    return _result("relationship", n, steps, sentence, numbers=nums,
                   chart={"kind": "scatter", "x": d["a"].tolist(), "y": d["b"].tolist()})


def _gsq(table: np.ndarray, expected: np.ndarray) -> tuple[float, float, int]:
    m = table > 0
    g = 2 * float((table[m] * np.log(table[m] / expected[m])).sum())
    dof = (table.shape[0] - 1) * (table.shape[1] - 1) if table.ndim == 2 and min(table.shape) > 1 else table.size - 1
    return g, float(stats.chi2.sf(g, max(dof, 1))), dof


def r_split(t, a, b):
    ct = pd.crosstab(t.df[a].astype(str), t.df[b].astype(str))
    n = int(ct.values.sum())
    tab = ct.to_numpy().astype(float)
    if min(tab.shape) < 2:
        return _result("split", n, [], "Only one kind on one side, so there is no split to compare.")
    chi, p, dof, exp = stats.chi2_contingency(tab, correction=False)
    g, gp, _ = _gsq(tab, exp)
    shares = (ct.div(ct.sum(axis=1), axis=0) * 100).round(1)
    steps = [f"{a} × {b}: {n} counted"] + [f"{r}: " + ", ".join(f"{c} {shares.loc[r, c]}%" for c in shares.columns) for r in shares.index[:8]]
    steps += [f"Chi-square = {fmt(chi)}, {dof} degrees of freedom, {pv(p)}", f"G-square = {fmt(g)}, {pv(gp)}"]
    small = (exp < 5).any()
    if small and tab.shape == (2, 2):
        fp = stats.fisher_exact(tab).pvalue
        steps.append(f"Some expected counts are under 5, so Fisher's exact test: {pv(fp)}")
        p = fp
    elif small:
        steps.append("Some expected counts are under 5, so read these with care")
    what = "The " + "/".join(ct.columns) + " split" if len(ct.columns) == 2 else b
    sentence = (f"{what} differs by {a}, and that is {strength(p)} ({pv(p)})." if p < 0.05
                else f"{what} is about the same across {a}; any difference {strength(p)} ({pv(p)}).")
    return _result("split", n, steps, sentence, data="thin" if small and n >= NEED["split"][0] else None,
                   note="Some platforms or groups have only a few counts, so read it with care." if small else None,
                   numbers={"chi2": chi, "g2": g, "p": p},
                   chart={"kind": "stacked", "rows": shares.index.tolist(), "cols": shares.columns.tolist(), "values": shares.values.tolist()})


def r_even_split(t, a):
    counts = t.df[a].astype(str).value_counts()
    n = int(counts.sum())
    obs = counts.to_numpy().astype(float)
    exp = np.full_like(obs, n / len(obs))
    chi, p = stats.chisquare(obs)
    g, gp, _ = _gsq(obs, exp)
    steps = [f"{k}: {v} ({fmt(v / n * 100, 1)}%)" for k, v in counts.items()][:12]
    steps += [f"Even split would be {fmt(n / len(obs), 1)} each", f"Chi-square = {fmt(chi)}, {pv(p)}", f"G-square = {fmt(g)}, {pv(gp)}"]
    sentence = (f"The split is really uneven ({pv(p)}): {counts.index[0]} leads with {fmt(counts.iloc[0] / n * 100, 0)}%."
                if p < 0.05 else f"The split looks uneven, but that {strength(p)} ({pv(p)}).")
    return _result("even_split", n, steps, sentence, numbers={"chi2": chi, "g2": g, "p": p},
                   chart={"kind": "bars", "labels": counts.index.tolist(), "values": counts.tolist()})


def r_share_trend(t, g):
    d = t.df[[t.time, g]].dropna()
    d = d.assign(x=d[t.time].map(_when)).dropna()
    first = sorted(d[g].astype(str).unique())[0]
    d["day"] = np.floor(d["x"] * 365.25) / 365.25 if d["x"].max() - d["x"].min() < 2 else np.floor(d["x"])
    per = d.groupby("day")[g].apply(lambda s: (s.astype(str) == first).mean() * 100)
    sizes = d.groupby("day").size()
    n = len(d)
    steps = [f"{len(per)} periods, {n} counted", "Share '" + first + "' by period: " + ", ".join(f"{fmt(v, 0)}%" for v in per.tolist()[:14])]
    if len(per) < 3:
        return _result("trend", len(per), steps, f"Only {len(per)} periods; a shift over time needs at least 3.")
    tau = stats.kendalltau(per.index, per.values)
    lr = stats.linregress(per.index, per.values)
    steps += [f"Kendall rank trend: tau = {fmt(tau.statistic)}, {pv(tau.pvalue)}", f"Fitted line: {fmt(lr.slope, 2)} points per period"]
    way = "rising" if lr.slope > 0 else "falling"
    sentence = (f"The '{first}' share is {way}, {strength(tau.pvalue)} ({pv(tau.pvalue)})." if tau.pvalue < 0.05
                else f"The '{first}' share moves around, but any trend {strength(tau.pvalue)} ({pv(tau.pvalue)}).")
    return _result("trend", int(sizes.min()) if len(sizes) else 0, steps, sentence, data=enough("trend", len(per))[0],
                   numbers={"p": tau.pvalue}, chart={"kind": "line", "x": per.index.tolist(), "y": per.values.tolist()})


def r_shape(t, v):
    x = col(t, v).dropna().to_numpy()
    n = len(x)
    q1, q3 = np.percentile(x, [25, 75])
    out = int(((x < q1 - 1.5 * (q3 - q1)) | (x > q3 + 1.5 * (q3 - q1))).sum())
    sk = float(stats.skew(x)) if n > 2 else float("nan")
    steps = [f"{n} values", f"Average {fmt(x.mean())}, middle {fmt(np.median(x))}", f"Middle half between {fmt(q1)} and {fmt(q3)}",
             f"Skew: {fmt(sk, 2)}", f"Outliers: {out}"]
    if 3 <= n <= 5000 and np.ptp(x) > 0:
        sp = stats.shapiro(x).pvalue
        steps.append(f"Shapiro-Wilk normality: {pv(sp)}")
    lop = "lopsided, with a long tail " + ("up" if sk > 0 else "down") if abs(sk) > 1 else "fairly even"
    sentence = f"The middle value is {fmt(np.median(x))}; the spread is {lop}" + (f", with {out} outliers." if out else ".")
    return _result("shape", n, steps, sentence, numbers={"median": float(np.median(x)), "skew": sk, "outliers": out},
                   chart={"kind": "histogram", "values": x.tolist()})


BENFORD = np.log10(1 + 1 / np.arange(1, 10))


def r_benford(t, v):
    x = col(t, v).dropna()
    x = x[x > 0]
    first = x.map(lambda z: int(f"{z:e}"[0])).value_counts().reindex(range(1, 10), fill_value=0).to_numpy().astype(float)
    n = int(first.sum())
    exp = BENFORD * n
    chi, p = stats.chisquare(first, exp)
    mad = float(np.abs(first / n - BENFORD).mean())
    steps = [f"{n} numbers; first digits counted"] + [f"{d}: {fmt(first[d - 1] / n * 100, 1)}% (Benford {fmt(BENFORD[d - 1] * 100, 1)}%)" for d in range(1, 10)]
    steps += [f"Chi-square = {fmt(chi)}, {pv(p)}", f"Average gap from Benford (MAD) = {fmt(mad, 4)}"]
    fits = mad < 0.012
    sentence = ("The first digits follow Benford's law, as natural figures do." if fits
                else "The first digits stray from Benford's law. That is a reason to look closer, not proof anything is wrong.")
    return _result("benford", n, steps, sentence, numbers={"mad": mad, "p": p},
                   chart={"kind": "bars", "labels": [str(d) for d in range(1, 10)], "values": (first / n * 100).tolist(),
                          "expected": (BENFORD * 100).tolist()})


RUNNERS = {"change": r_change, "trend": r_trend, "breakpoint": r_breakpoint, "two_groups": r_two_groups,
           "many_groups": r_many_groups, "relationship": r_relationship, "split": r_split, "even_split": r_even_split,
           "share_trend": r_share_trend, "shape": r_shape, "benford": r_benford}


# ------------------------------------------------------------------ single figure: a share out of n
def share(agree: int, n: int, against: float = 0.5) -> dict:
    """A single share (e.g. 68 of 110 agree): is it really different from a coin flip, and how sure are we?"""
    p_hat = agree / n if n else float("nan")
    status, note = enough("share", n)
    if n == 0:
        return {"steps": [], "sentence": "Nothing counted yet.", "data": "too_few", "data_note": note, "numbers": {}}
    lo, hi = _wilson(agree, n)
    test = stats.binomtest(agree, n, against)
    steps = [f"{agree} of {n} = {fmt(p_hat * 100, 1)}%", f"95% range (Wilson): {fmt(lo * 100, 1)}% to {fmt(hi * 100, 1)}%",
             f"Exact binomial test against {fmt(against * 100, 0)}%: {pv(test.pvalue)}"]
    sentence = (f"{fmt(p_hat * 100, 0)}% agree; the true share is likely between {fmt(lo * 100, 0)}% and {fmt(hi * 100, 0)}%, "
                + ("so the lean is real." if test.pvalue < 0.05 else "so it could still be an even split."))
    return {"steps": steps, "sentence": sentence, "data": status, "data_note": note,
            "numbers": {"share": p_hat, "low": lo, "high": hi, "p": test.pvalue}, "ok": True}


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)
