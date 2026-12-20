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
    "benford": (50, 300), "paired": (2, 6),
}
MEASURE_NAMES = re.compile(r"^(measure|metric|nutrient|attribute|feature|stat|statistic)$", re.I)
ROUNDED_HINT = re.compile(r"price|cost|fee|fare|wage|salary|income|rent|\$|€|£|¥|₹|usd|eur|gbp|dollar|euro|pound|rate|average|mean|per\b|ratio|index", re.I)


# ------------------------------------------------------------------ reading the table
# A number as it is written in a table cell: "$2.769", "US$1.29/gal", "2.50 EUR", "12.5 g", "1,234.5", "2,50 €", "1.2 million".
# A short currency or unit may sit before or after it; anything with a second number in it (dates, ranges) is not one number.
CELL = re.compile(r"(?:[^\w\s\-−+]{1,2}|[A-Za-z]{1,3}[$€£¥₹]|[A-Z]{3})?\s?([-−+]?\d[\d,]*(?:\.\d+)?)\s?(%|[^\d\s][^\d]{0,22})?")
SCALE = (("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3), ("bn", 1e9), ("mn", 1e6))


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    # Pages copied as markdown escape their punctuation ("2\\.715", "1\\,200"): unescape before reading.
    s = re.sub(r"\\([.,\-+%$])", r"\1", str(v)).strip().replace("\u00a0", " ").replace("\u2009", "")
    m = CELL.fullmatch(s)
    if not m:
        return None
    raw, rest = m.group(1).replace("−", "-"), (m.group(2) or "").strip().lower()
    if re.fullmatch(r"[-+]?\d+,\d{1,2}", raw):           # decimal comma: "2,50"
        raw = raw.replace(",", ".")
    elif "," in raw and not re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+(\.\d+)?", raw):
        return None                                          # "1,2,3" is a list, not a number
    try:
        x = float(raw.replace(",", ""))
    except ValueError:
        return None
    for word, k in SCALE:
        if rest == word or rest.startswith(word + " "):
            return x * k
    return x if math.isfinite(x) else None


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
        return "too_few", f"This needs at least {least} observations and we have {n}."
    if n < solid:
        return "thin", f"Based on a small sample ({n})."
    return "solid", f"Sample size {n}."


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
    return "test unavailable" if not math.isfinite(p) else "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def evidence(p):
    if not math.isfinite(p):
        return "there isn’t enough variation to test it"
    return "the pattern looks unlikely to be chance alone" if p < .05 else "the pattern could be due to chance"


def amount(x, unit="", gap=False):
    unit = unit.strip()
    if gap and unit.lower() in ("%", "percent", "percentage"):
        unit = "percentage point" if abs(x) == 1 else "percentage points"
    if unit in ("$", "£", "€", "¥", "₹", "US$"):
        return unit + fmt(x)
    return (fmt(x) + ("" if unit == "%" else " ") + unit).strip()


def measure(t, v):
    label = v.replace("_", " ")
    match = re.search(r"\s*[\[(]([^][()]+)[])]$", label)
    if match and (not t.unit or t.unit == match[1]):
        return label[:match.start()].strip(), match[1]
    if t.unit:
        return label, t.unit
    # Keep units printed in the cells only when the whole column agrees.
    units = set()
    for raw in t.df[v].dropna():
        cell = CELL.fullmatch(str(raw).strip())
        if cell:
            suffix = (cell[2] or "").strip()
            prefix = cell[0][:cell.start(1)].strip()
            units.add(prefix or suffix)
    unit = units.pop() if len(units) == 1 else ""
    return label, "" if any(unit.lower() == k or unit.lower().startswith(k + " ") for k,_ in SCALE) else unit


def movement(delta, unit):
    if not delta:
        return "stayed level"
    return ("rose by " if delta > 0 else "fell by ") + amount(abs(delta), unit, True)


def comparison(means, label, unit):
    hi, lo = max(means, key=means.get), min(means, key=means.get)
    gap = means[hi] - means[lo]
    if not gap:
        return f"All groups have the same {label} at {amount(means[hi], unit)}"
    return f"{hi} is higher than {lo} by {amount(gap, unit, True)} for {label}"


# ------------------------------------------------------------------ offers
def offers(table: dict) -> dict:
    """Every analysis that fits the data in hand, best first, each with how far its data can be trusted."""
    t = read(table)
    out: list[dict] = []
    measure = _measure_col(t)
    if measure:
        things = [c for c in t.numeric][:3]
        for i, a in enumerate(things):
            for b in things[i + 1:]:
                n = int((col(t, a).notna() & col(t, b).notna()).sum())
                status, note = enough("paired", n)
                out.append({"id": f"paired|{a}|{b}", "kind": "comparing things", "label": f"How do {short(a, 30)} and {short(b, 30)} compare across the measures?",
                            "why": "Gap per measure, who is higher on each, a sign test and a Wilcoxon test on the ratios, so units never mix.",
                            "n": n, "data": status, "data_note": note})
        return {"columns": {"time": t.time, "numbers": t.numeric, "groups": t.groups, "measure": measure}, "offers": out[:MAX_OFFERS]}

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
                    "Compare the gap. Testing it needs more observations." if single
                    else "Welch t-test, or Mann-Whitney when the values are lopsided, plus how big the gap is.",
                    max(2, int(sizes.min())) if single else int(sizes.min()), "two_groups")
            elif 3 <= k <= 12 and sizes.max() >= 2:
                add(f"many_groups|{v}|{g}", "comparing groups", f"Does {v} really differ across {g}?",
                    "ANOVA, or Kruskal-Wallis when the values are lopsided.", int(sizes[sizes > 0].min()), "many_groups")
        n = int(col(t, v).notna().sum())
        if n >= NEED["shape"][0]:
            add(f"shape|{v}", "spread", f"What does the spread of {v} look like?",
                "See the median, range and unusual values.", n, "shape")
        x = col(t, v)
        pos = x[x > 0]
        if len(pos) >= 20 and pos.max() / max(pos.min(), 1e-12) >= 100:
            add(f"benford|{v}", "split", f"Do the {v} figures look natural? (Benford's law)",
                "Compare the first digits with Benford’s pattern. Differences alone cannot establish fraud.", len(pos), "benford")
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


def _measure_col(t: Table) -> str | None:
    """A matched table: one row per measure, a column per thing. Its columns are things, never one measure."""
    m = next((c for c in t.df.columns if MEASURE_NAMES.match(str(c))), None)
    return m if m and len(t.numeric) >= 2 else None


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
    used = [a for a in args if a in t.numeric]
    if any(_rounded(t, c) for c in used):
        res["rounded"] = True
        res["data_note"] = ("Small changes may be hidden in rounded data. "
                            + (res.get("data_note") or "")).strip()
    return res


def _rounded(t: Table, c: str) -> bool:
    """Whole numbers where the measure is normally written with decimals (a price, an average, a rate)."""
    x = col(t, c).dropna()
    if len(x) < 3 or not (x == x.round()).all() or x.abs().max() >= 100:
        return False
    return bool(ROUNDED_HINT.search(f"{c} {t.unit}"))


def _result(kind, n, steps, sentence, data=None, numbers=None, chart=None, note=None):
    status, plain = enough(kind, n)
    if chart is None and n < NEED[kind][0]:
        chart = {"kind": "sample", "count": n, "minimum": NEED[kind][0]}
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
    label, unit = measure(t, v)
    steps = [f"In {yr(x0)} the figure was {amount(y0, unit)}.",
             f"In {yr(x1)} it was {amount(y1, unit)}.",
             f"Subtracting the first from the last gives {amount(y1-y0, unit, True)}."]
    nums = {"first": y0, "last": y1, "change": y1 - y0}
    sentence = f"{label} {movement(y1-y0, unit)} from {yr(x0)} to {yr(x1)}"
    if y0 > 0 and y1 > 0 and span > 0:
        cagr = (y1 / y0) ** (1 / span) - 1
        nums["yearly_rate"] = cagr
        steps.append(f"A steady change of {fmt(cagr * 100, 2)}% per year would connect those two figures.")
        if abs(cagr) > 1e-9:
            years = math.log(2 if cagr > 0 else 0.5) / math.log(1 + cagr)
            nums["doubling_years"] = years
            steps.append(f"At that rate it {'doubles' if cagr > 0 else 'halves'} every {fmt(years, 1)} years")
            sentence += f", and at that pace it {'doubles' if cagr > 0 else 'halves'} every {fmt(years, 1)} years"
    fit = np.polyval(np.polyfit(s["x"], s["y"], 1), s["x"]).tolist() if len(s) >= 3 else None
    return _result("change", len(s), steps, sentence + ".", numbers=nums,
                   chart={"kind": "line", "x": s["x"].tolist(), "y": s["y"].tolist(), "fit": fit,
                          "start": [float(x0), float(y0)], "end": [float(x1), float(y1)], "rate": nums.get("yearly_rate")})


def r_trend(t, v, g=""):
    s = _pick_series(t, v, g)
    n = len(s)
    if n < 3:
        return _result("trend", n, [], f"A trend needs at least 3 observations and we have {n}.")
    lr = stats.linregress(s["x"], s["y"])
    tau = stats.kendalltau(s["x"], s["y"])
    steps = [f"We compared {n} observations from {yr(s['x'].min())} to {yr(s['x'].max())}",
             f"The line explains {fmt(lr.rvalue ** 2 * 100, 1)}% of the variation ({pv(lr.pvalue)}).",
             f"We checked whether later figures generally rank higher or lower (Kendall, {pv(tau.pvalue)})."]
    label, unit = measure(t, v)
    p = max(lr.pvalue, tau.pvalue)
    sentence = (f"{label} {movement(lr.slope, unit)} per year on average, and {evidence(p)}."
                if lr.slope else f"The fitted line for {label} is flat.")
    fit = (lr.intercept + lr.slope * s["x"]).tolist()
    return _result("trend", n, steps, sentence, numbers={"slope": lr.slope, "r2": lr.rvalue ** 2, "p": p},
                   chart={"kind": "line", "x": s["x"].tolist(), "y": s["y"].tolist(), "fit": fit})


def r_breakpoint(t, v, g=""):
    s = _pick_series(t, v, g)
    n = len(s)
    if n < 6:
        return _result("breakpoint", n, [], f"Finding a turning point needs 6 observations and we have {n}.")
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
    label, unit = measure(t, v)
    steps = [f"Two lines fit best when we split the series at {at}.",
             f"The total squared error fell from {fmt(whole)} to {fmt(split)}.",
             f"We chose the date after looking at the data, so the Chow test is exploratory ({pv(p)}).",
             f"The average went from {amount(before.mean(), unit)} to {amount(after.mean(), unit)} (Welch test, {pv(w.pvalue)})."]
    hint = "a possible turning point" if p < .05 else "a shift that could be chance"
    sentence = (f"The yearly change in {label} went from {amount(sb,unit,True)} to {amount(sa,unit,True)} "
                f"around {at}, {hint}.")
    return _result("breakpoint", n, steps, sentence, numbers={"at": float(x[best]), "p": p, "slope_before": sb, "slope_after": sa},
                   chart={"kind": "line", "x": x.tolist(), "y": y.tolist(), "break": float(x[best]),
                          "levels": {"before": float(before.mean()), "after": float(after.mean())}})


def _ci(a) -> list[float]:
    """Average with its 95% interval (t distribution); one value is its own interval."""
    a = np.asarray(a, dtype=float)
    m = float(a.mean())
    if len(a) < 2 or np.ptp(a) == 0:
        return [m, m, m]
    h = float(stats.t.ppf(0.975, len(a) - 1) * a.std(ddof=1) / math.sqrt(len(a)))
    return [m, m - h, m + h]


def _groups(t, v, g):
    d = pd.DataFrame({"g": t.df[g].astype(str), "y": col(t, v)}).dropna()
    return {k: s["y"].to_numpy() for k, s in d.groupby("g")}


def _lopsided(*samples) -> bool:
    return any(len(s) >= 8 and stats.shapiro(s).pvalue < 0.05 for s in samples if np.ptp(s) > 0)


def r_two_groups(t, v, g):
    (na, a), (nb, b) = list(_groups(t, v, g).items())[:2]
    n = min(len(a), len(b))
    label, unit = measure(t, v)
    means = {na: a.mean(), nb: b.mean()}
    summary = comparison(means, ("average " if max(len(a),len(b)) > 1 else "") + label, unit)
    steps = group_steps({na:a, nb:b}, unit)
    if n < 2:
        return _result("two_groups", n, steps, summary + ", but we need more observations to test the gap.",
                       data="thin", chart=group_chart({na:a, nb:b}))
    lop = _lopsided(a, b)
    if lop:
        r = stats.mannwhitneyu(a, b)
        eff = 1 - 2 * r.statistic / (len(a) * len(b))
        steps.append(f"Extreme values can pull the average, so we also compared ranks (Mann-Whitney, {pv(r.pvalue)}).")
        p = r.pvalue
    else:
        r = stats.ttest_ind(a, b, equal_var=False)
        sd = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2) if n > 1 else float("nan")
        eff = (a.mean() - b.mean()) / sd if sd else float("nan")
        steps.append(f"We compared the averages allowing for different spreads (Welch, {pv(r.pvalue)}).")
        p = r.pvalue
    sentence = f"{summary}, and {evidence(p)}."
    return _result("two_groups", n, steps, sentence, numbers={"p": p, "effect": eff},
                   chart=group_chart({na:a, nb:b}))


def group_chart(groups):
    return {"kind": "box", "groups": {k: s.tolist() for k,s in groups.items()},
            "ci": {k: _ci(s) for k,s in groups.items()}}


def group_steps(groups, unit):
    return [f"{k} has one observation of {amount(s[0], unit)}." if len(s) == 1 else
            f"{k} averages {amount(s.mean(), unit)} across {len(s)} observations."
            for k,s in groups.items()]


def r_many_groups(t, v, g):
    gs = {k: s for k, s in _groups(t, v, g).items() if len(s)}
    n = min(len(s) for s in gs.values())
    label, unit = measure(t, v)
    steps = group_steps(gs, unit)
    summary = comparison({k:s.mean() for k,s in gs.items()}, "average " + label, unit)
    usable = [s for s in gs.values() if len(s) >= 2]
    if len(usable) < 2:
        return _result("many_groups", n, steps, summary + ", but there are too few repeats to test the gap.",
                       chart=group_chart(gs))
    if _lopsided(*usable):
        r = stats.kruskal(*usable)
        steps.append(f"We compared ranks because the values are unevenly spread (Kruskal-Wallis, {pv(r.pvalue)}).")
    else:
        r = stats.f_oneway(*usable)
        steps.append(f"We compared the variation within groups with the variation between groups (ANOVA, {pv(r.pvalue)}).")
    if len(usable) != len(gs):
        steps.append("Only groups with repeated observations enter the test.")
    sentence = f"{summary}, and {evidence(r.pvalue)} across the tested groups."
    return _result("many_groups", n, steps, sentence, numbers={"p": r.pvalue}, chart=group_chart(gs))


def r_relationship(t, a, b):
    d = pd.DataFrame({"a": col(t, a), "b": col(t, b)}).dropna()
    n = len(d)
    if n < 3:
        return _result("relationship", n, [], f"A relationship needs at least 4 pairs and we have {n}.")
    pr, sr = stats.pearsonr(d["a"], d["b"]), stats.spearmanr(d["a"], d["b"])
    lr = stats.linregress(d["a"], d["b"])
    steps = [f"We matched {n} pairs.",
             f"We checked for a straight-line link (Pearson, {pv(pr.pvalue)}) and compared ranks (Spearman, {pv(sr.pvalue)})."]
    nums = {"r": pr.statistic, "p": pr.pvalue, "slope": lr.slope}
    if (d > 0).all().all() and n >= 4:
        e = stats.linregress(np.log(d["a"]), np.log(d["b"])).slope
        nums["elasticity"] = e
        steps.append(f"A 1% increase in {a} goes with a {fmt(abs(e), 2)}% {'increase' if e >= 0 else 'decrease'} in {b}.")
    p = max(pr.pvalue, sr.pvalue)
    x, xu = measure(t, a)
    y, yu = measure(t, b)
    link = f"An increase of {amount(1,xu,True)} in {x} goes with {amount(abs(lr.slope),yu,True)} {'more' if lr.slope >= 0 else 'less'} {y}"
    sentence = link + (", a clear link but not proof of cause." if p < .05 else ", but that link could be chance.")
    return _result("relationship", n, steps, sentence, numbers=nums,
                   chart={"kind": "scatter", "x": d["a"].tolist(), "y": d["b"].tolist(), "fit": [float(lr.intercept), float(lr.slope)],
                          "xlabel": a, "ylabel": b})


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
    steps += [f"We checked whether the groups split alike (chi-square, {pv(p)}), then cross-checked with G-square ({pv(gp)})."]
    small = (exp < 5).any()
    if small and tab.shape == (2, 2):
        fp = stats.fisher_exact(tab).pvalue
        steps.append(f"Some expected counts are under 5, so Fisher's exact test: {pv(fp)}")
        p = fp
    elif small:
        steps.append("Some expected counts are under 5, so read these with care")
    rates = ct.iloc[:,0] / ct.sum(axis=1) * 100
    summary = comparison(rates.to_dict(), f"the share marked “{ct.columns[0]}”", "%")
    sentence = f"{summary}, and {evidence(p)} across the full split."
    return _result("split", n, steps, sentence, data="thin" if small and n >= NEED["split"][0] else None,
                   note="Some platforms or groups have only a few counts, so read it with care." if small else None,
                   numbers={"chi2": chi, "g2": g, "p": p},
                   chart={"kind": "stacked", "rows": shares.index.tolist(), "cols": shares.columns.tolist(), "values": shares.values.tolist(),
                          "ci": [[v * 100 for v in _wilson(int(ct.iloc[i, 0]), int(ct.iloc[i].sum()))] for i in range(len(ct))]})


def r_even_split(t, a):
    counts = t.df[a].astype(str).value_counts()
    n = int(counts.sum())
    obs = counts.to_numpy().astype(float)
    exp = np.full_like(obs, n / len(obs))
    chi, p = stats.chisquare(obs)
    g, gp, _ = _gsq(obs, exp)
    steps = [f"{k}: {v} ({fmt(v / n * 100, 1)}%)" for k, v in counts.items()][:12]
    steps += [f"Even split would be {fmt(n / len(obs), 1)} each", f"We checked the counts against an even split (chi-square, {pv(p)} and G-square, {pv(gp)})."]
    summary = comparison((counts / n * 100).to_dict(), "share of the total", "%")
    sentence = f"{summary}, and {evidence(p)}."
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
        return _result("trend", len(per), steps, f"A trend needs 3 periods and we have {len(per)}.")
    tau = stats.kendalltau(per.index, per.values)
    lr = stats.linregress(per.index, per.values)
    steps += [f"We checked whether later figures generally rank higher or lower (Kendall, {pv(tau.pvalue)}).", f"Fitted line: {fmt(lr.slope, 2)} points per period"]
    sentence = f"The share marked “{first}” {movement(per.iloc[-1]-per.iloc[0], '%')} from start to finish, and {evidence(tau.pvalue)}."
    return _result("trend", int(sizes.min()) if len(sizes) else 0, steps, sentence, data=enough("trend", len(per))[0],
                   numbers={"p": tau.pvalue}, chart={"kind": "line", "x": per.index.tolist(), "y": per.values.tolist()})


def r_shape(t, v):
    x = col(t, v).dropna().to_numpy()
    n = len(x)
    q1, q3 = np.percentile(x, [25, 75])
    out = int(((x < q1 - 1.5 * (q3 - q1)) | (x > q3 + 1.5 * (q3 - q1))).sum())
    sk = float(stats.skew(x)) if n > 2 else float("nan")
    label, unit = measure(t, v)
    steps = [f"The average across {n} observations is {amount(x.mean(),unit)}.",
             f"The median is {amount(np.median(x),unit)}.",
             f"We found {out} observations more than 1.5 box widths beyond the quartiles."]
    if 3 <= n <= 5000 and np.ptp(x) > 0:
        sp = stats.shapiro(x).pvalue
        steps.append(f"We checked how closely the readings follow a bell curve (Shapiro-Wilk, {pv(sp)}).")
    sentence = f"For {label}, the median is {amount(np.median(x),unit)} and the central half spans {amount(q1,unit)} to {amount(q3,unit)}."
    return _result("shape", n, steps, sentence, numbers={"median": float(np.median(x)), "skew": sk, "outliers": out},
                   chart={"kind": "histogram", "values": x.tolist(), "median": float(np.median(x)),
                          "bins": [[float(lo), float(hi), int(c)] for c, lo, hi in zip(*_bins(x))]})


def _bins(x):
    counts, edges = np.histogram(x, bins=min(16, max(4, int(math.sqrt(len(x))))))
    return counts, edges[:-1], edges[1:]


BENFORD = np.log10(1 + 1 / np.arange(1, 10))


def r_benford(t, v):
    x = col(t, v).dropna()
    x = x[x > 0]
    first = x.map(lambda z: int(f"{z:e}"[0])).value_counts().reindex(range(1, 10), fill_value=0).to_numpy().astype(float)
    n = int(first.sum())
    exp = BENFORD * n
    chi, p = stats.chisquare(first, exp)
    mad = float(np.abs(first / n - BENFORD).mean())
    steps = [f"We counted the first digits of {n} numbers."] + [f"{d}: {fmt(first[d - 1] / n * 100, 1)}% (Benford {fmt(BENFORD[d - 1] * 100, 1)}%)" for d in range(1, 10)]
    steps += [f"We compared the counts with the expected pattern (chi-square, {pv(p)})."]
    fits = mad < 0.012
    match = "follow" if fits else "stray from"
    sentence = f"The first digits in {v} {match} Benford’s pattern with an average gap of {amount(mad*100, '%', True)}."
    return _result("benford", n, steps, sentence, numbers={"mad": mad, "p": p},
                   chart={"kind": "bars", "labels": [str(d) for d in range(1, 10)], "values": (first / n * 100).tolist(),
                          "expected": (BENFORD * 100).tolist()})


ENERGY = re.compile(r"\b(kcal|calories?|cal|kj|kilojoules?|energy)\b", re.I)
COST = re.compile(r"\b(price|cost|fee|fare)\b|[$€£¥₹]|\b(usd|eur|gbp)\b", re.I)
AMOUNT = re.compile(r"\b(serving|portion|weight|mass|size|amount)\b", re.I)


def r_paired(t, a, b):
    """Two things side by side across several measures. Each measure is compared only with itself (its own unit), and the
    tests run on ratios, which have no unit, so grams are never weighed against calories."""
    m = _measure_col(t)
    unit = t.df["unit"].astype(str) if "unit" in t.df else pd.Series([""] * len(t.df))
    d = pd.DataFrame({"measure": t.df[m].astype(str), "unit": unit.replace({"nan": "", "None": ""}), "a": col(t, a), "b": col(t, b)}).dropna()
    d = d[d["measure"].str.strip() != ""].drop_duplicates("measure")
    k = len(d)
    if k == 0:
        return _result("paired", 0, [], f"No measure has a value for both {a} and {b}, so they cannot be compared yet.")
    rows, steps = [], []
    for r in d.itertuples():
        gap = (r.a - r.b) / abs(r.b) * 100 if r.b else float("nan")
        lead = a if r.a > r.b else b if r.b > r.a else ""
        rows.append({"measure": r.measure, "unit": r.unit, "a": float(r.a), "b": float(r.b),
                     "gap_pct": gap if math.isfinite(gap) else None, "lead": lead})
        steps.append(f"For {r.measure}, {a} has {amount(r.a,r.unit)} and {b} has {amount(r.b,r.unit)}.")
    na, nb = sum(r["lead"] == a for r in rows), sum(r["lead"] == b for r in rows)
    nums = {"a_leads": na, "b_leads": nb, "ties": k - na - nb}
    p = None
    if na + nb:
        p = float(stats.binomtest(na, na + nb, 0.5).pvalue)
        nums["sign_p"] = p
        steps.append(f"We counted how often each side led, ignoring ties (sign test, {pv(p)}).")
    pos = d[(d["a"] > 0) & (d["b"] > 0)]
    if len(pos):
        logr = np.log(pos["a"].to_numpy() / pos["b"].to_numpy())
        gm = float(np.exp(logr.mean()))
        nums["typical_ratio"] = gm
        steps.append(f"Across positive measures, {a} is typically {fmt(gm*100, 1)}% of {b} (geometric mean).")
        if len(pos) >= 2 and np.any(logr != 0):
            w = stats.wilcoxon(logr)
            nums["wilcoxon_p"] = float(w.pvalue)
            steps.append(f"We checked whether the relative gaps consistently favor one side (Wilcoxon, {pv(w.pvalue)}).")
    bases = []
    for name, rx, per in (("energy", ENERGY, 100.0), ("cost", COST, 1.0), ("amount", AMOUNT, 100.0)):
        base = d[d.apply(lambda r: bool(rx.search(f"{r['measure']} {r['unit']}")), axis=1) & (d["a"] > 0) & (d["b"] > 0)]
        if base.empty:
            continue
        ba, bb, bu = float(base.iloc[0]["a"]), float(base.iloc[0]["b"]), str(base.iloc[0]["unit"]).strip()
        others = d.drop(base.index)
        if others.empty:
            continue
        label = f"per {fmt(per, 0)} {bu}".strip() if bu else f"per {name}"
        brows = [{"measure": r.measure, "unit": f"{r.unit} {label}".strip(), "a": float(r.a / ba * per), "b": float(r.b / bb * per),
                  "lead": a if r.a / ba > r.b / bb else b if r.b / bb > r.a / ba else ""} for r in others.itertuples()]
        bases.append({"name": label, "rows": brows})
        ka = sum(r["lead"] == a for r in brows)
        steps.append(f"Fair basis {label}: {a} higher on {ka} of {len(brows)}, {b} on {sum(r['lead'] == b for r in brows)}")
    first = next((row for row in rows if row["lead"]), None)
    if first:
        high, low = (a,b) if first["lead"] == a else (b,a)
        gap = amount(abs(first["a"] - first["b"]), first["unit"], True)
        metric = first["measure"]
        summary = f"{metric[:1].upper() + metric[1:]} is {gap} higher for {high} than for {low}"
        pattern = ("neither leads overall" if na == nb else
                   f"{max(na,nb)} of {k} measures are higher for {a if na > nb else b}")
        limit = "a consistent pattern" if p is not None and p < .05 else "only an observed gap"
        sentence = (f"{summary}, but one measure can only show the gap." if k == 1 else
                    f"{summary}, and {pattern} ({limit}).")
    else:
        sentence = f"{a} and {b} match on every measure."
    return _result("paired", k, steps, sentence, numbers=nums,
                   chart={"kind": "butterfly", "things": [a, b], "rows": rows, "bases": bases,
                          "score": {a: na, b: nb, "tie": k - na - nb}})


RUNNERS = {"paired": r_paired, "change": r_change, "trend": r_trend, "breakpoint": r_breakpoint, "two_groups": r_two_groups,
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
    steps = [f"{agree} of {n} = {fmt(p_hat * 100, 1)}%", f"The 95% interval runs from {fmt(lo * 100, 1)}% to {fmt(hi * 100, 1)}%.",
             f"We compared the count with a {fmt(against * 100, 0)}% share (binomial test, {pv(test.pvalue)})."]
    gap = p_hat - against
    direction = "above" if gap > 0 else "below"
    where = f"{amount(abs(gap)*100, '%', True)} {direction}" if gap else "exactly at"
    sentence = f"{amount(p_hat*100,'%')} agree, {where} {amount(against*100,'%')}, and {evidence(test.pvalue)}."
    return {"steps": steps, "sentence": sentence, "data": status, "data_note": note,
            "numbers": {"share": p_hat, "low": lo, "high": hi, "p": test.pvalue}, "ok": True,
            "chart": {"kind": "share", "share": p_hat * 100, "low": lo * 100, "high": hi * 100, "agree": agree, "n": n}}


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)
