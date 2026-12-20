"""FLOW steps 5-8 for every numeric answer, from any source: keep the full data, run Python analysis on it,
and return what the analysis found plus what can be charted, tweaked, drilled into or compared."""
from __future__ import annotations

from brain.timing import timed
import math
import re

import pandas as pd
from scipy import stats as sstats

from . import adjust, charts, recommend
from .tables import range_of, year_of
from .grounding import canonical_unit, numeric_value, stated_units, adjacent_units

# Measures of a fixed physical thing do not change over time; no "over time" drill-down for them.
FIXED = {"height", "tall", "elevation", "altitude", "length", "long", "area", "depth", "deep", "distance",
         "diameter", "radius", "size", "width", "mass", "coastline", "volume", "span"}
TIME_COLS = ("year", "Year", "date", "Date", "season", "Season", "period", "month")


def _unit(u: str) -> str:
    u = (u or "").strip()
    if u.lower() in ("percent", "per cent", "%", "percentage", "pct", "% of total"):
        return "%"
    if u.lower() in ("count", "indicator units", "number", "value"):
        return ""
    return canonical_unit(u)


def frame(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        text = str(r.get("value", ""))
        unit = _unit(r.get("unit") or "")
        embedded = stated_units(text)
        adjacent = adjacent_units(r.get("quote", ""), text)
        if not unit and len(embedded | adjacent) == 1:
            unit = next(iter(embedded | adjacent))
        if not unit and len(embedded | adjacent) > 1:
            continue
        if unit and adjacent and unit not in adjacent:
            continue
        span = range_of(text)
        if span and (len(embedded) > 1 or (embedded and unit not in embedded)):
            span = None
        v = sum(span) / 2 if span else numeric_value(text, unit)
        if v is None or not math.isfinite(v):
            continue
        out.append({"thing": r.get("item") or r.get("title") or "value", "date": r.get("date") or "",
                    "year": year_of(r.get("date") or ""), "value": v, "low": span[0] if span else None,
                    "high": span[1] if span else None, "unit": unit,
                    "source": r.get("title") or "", "from_table": bool(r.get("from_table"))})
    return pd.DataFrame(out)


def n(x) -> str:
    return charts.number(float(x))


def nu(x, unit: str) -> str:
    """A number with its unit, so a percent never reads as a bare count."""
    if unit == "%":
        return f"{n(x)}%"
    return f"{n(x)} {unit}" if unit and len(unit) <= 24 else n(x)


def _series(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    dated = df.dropna(subset=["year"])
    out = {}
    for thing, g in dated.groupby("thing", sort=False):
        g = g.sort_values("year").drop_duplicates("year", keep="last")
        if len(g) >= 3:
            out[thing] = g
    return out


def _drill(thing, measure):
    return {"kind": "drill", "label": f"{thing} over time",
            "question": f"how has the {measure} of {thing} changed over the last 10 years",
            "fetch": f"yearly {measure} for {thing}"}


def _trend(thing: str, g: pd.DataFrame, measure: str, unit: str) -> tuple[list[str], list[dict]]:
    first, last = g.iloc[0], g.iloc[-1]
    change = last.value - first.value
    pct = change / first.value * 100 if first.value else None
    years = int(last.year - first.year)
    pts = " points" if unit == "%" else (f" {unit}" if unit else "")
    found = [f"{thing}: {nu(first.value, unit)} in {int(first.year)} to {nu(last.value, unit)} in {int(last.year)} "
             f"({'+' if change >= 0 else ''}{n(change)}{pts}" + (f", {pct:+.1f}%" if pct is not None else "") + ")."]
    if years > 0 and first.value > 0 and last.value > 0:
        found.append(f"{thing}: average change {((last.value / first.value) ** (1 / years) - 1) * 100:+.2f}% a year.")
    hi, lo = g.loc[g.value.idxmax()], g.loc[g.value.idxmin()]
    found.append(f"{thing}: highest {nu(hi.value, unit)} ({int(hi.year)}), lowest {nu(lo.value, unit)} ({int(lo.year)}).")
    steps = g.set_index("year")["value"].diff().dropna()
    offers = []
    if len(steps):
        jump = steps.abs().idxmax()
        found.append(f"{thing}: biggest change between readings was {'+' if steps[jump] >= 0 else ''}{n(steps[jump])}{pts}, up to {int(jump)}.")
        offers.append({"kind": "drill", "label": f"{thing} in {int(jump)}, month by month",
                       "question": f"{measure} of {thing} in {int(jump)} by month",
                       "fetch": f"monthly {measure} for {thing} in {int(jump)}"})
    if len(g) >= 4:
        fit = sstats.linregress(g["year"].astype(float), g["value"].astype(float))
        direction = ("rising" if fit.slope > 0 else "falling") if fit.pvalue < 0.05 else "no clear straight-line trend"
        found.append(f"{thing}: {direction} (fitted {'+' if fit.slope >= 0 else ''}{n(fit.slope)}{pts} a year, r² {fit.rvalue ** 2:.2f}).")
    return found, offers


def wants_series(item) -> bool:
    """The question asks how something changed over a span it names ("since 2010", "from 2019 to 2024")."""
    if not item or getattr(item, "comparison", "") == "versus":
        return False
    t = getattr(item, "time", None)
    asked_span = bool(t and t.start and t.end and not t.default_used and (t.end.year - t.start.year) >= 2)
    return getattr(item, "comparison", "") == "over time" or (getattr(item, "shape", "") == "over time" and asked_span)


def complete_annual_series(answer: dict, item) -> bool:
    """A workbench trend keeps observations in data and prose in table.

    Only suppress a second search when each annual sequence covers the
    explicit request. A missing year or finer-grained request still retries.
    """
    from .interpret import row_head

    if answer.get("kind") != "findings" or not answer.get("dig"):
        return False
    span = item.time
    if (not span.start or not span.end or span.default_used
            or span.end.year - span.start.year < 2 or row_head(item.need.row) != "year"):
        return False
    data = answer.get("data") or {}
    columns = data.get("columns") or []
    if len(columns) != 3 or columns[:2] != ["place", "year"]:
        return False
    series = {}
    for row in data.get("rows") or []:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            return False
        place, year, value = row
        if (not isinstance(place, str) or not place or type(year) is not int
                or type(value) not in (int, float) or not math.isfinite(value)):
            return False
        years = series.setdefault(place, set())
        if year in years:
            return False
        years.add(year)
    expected = set(range(span.start.year, span.end.year + 1))
    return bool(series) and all(expected <= years for years in series.values())


def points(answer: dict) -> int:
    """How many distinct dated readings an answer holds."""
    years = set()
    for r in answer.get("rows") or []:
        if isinstance(r, dict) and year_of(r.get("date") or "") is not None:
            years.add(year_of(r.get("date") or ""))
    t = answer.get("table") or {}
    cols = t.get("columns") or []
    tc = next((cols.index(c) for c in cols if c in TIME_COLS), None)
    if tc is not None:
        years |= {year_of(str(row[tc])) for row in t.get("rows") or [] if len(row) > tc} - {None}
    return len(years)


def analyse(df: pd.DataFrame, question: str, item, measure: str, unit: str, series_ok: bool):
    """(findings, offers, chart, headline) from the rows alone, all computed in Python."""
    changes = not (set(measure.lower().replace("-", " ").split()) & FIXED)
    found, offers, chart, headline = [], [], None, None
    series = _series(df) if series_ok else {}
    if series:
        first_thing, g = next(iter(series.items()))
        made = charts.series(pd.DataFrame({"Year": g["year"].astype(int), measure: g["value"].astype(float)}),
                             measure, unit or None, ordered_by="Year")
        chart = made["chart"] if made else None
        heads = []
        for thing, g in series.items():
            f, o = _trend(thing, g, measure, unit)
            found += f
            offers += o[:1]
            a, b = g.iloc[0], g.iloc[-1]
            pct = (b.value - a.value) / a.value * 100 if a.value else None
            heads.append(f"{thing}: {nu(a.value, unit)} in {int(a.year)} to {nu(b.value, unit)} in {int(b.year)}"
                         + (f" ({b.value - a.value:+.1f} percentage points)" if unit == "%" else (f" ({pct:+.1f}%)" if pct is not None else "")))
        headline = "; ".join(heads[:3]) + "."
        years = df["year"].dropna()
        offers.append({"kind": "tweak", "what": "period", "from": int(years.min()), "to": int(years.max())})
        offers.append({"kind": "analysis", "name": "trend", "label": "Fit a trend line"})
        offers.append({"kind": "analysis", "name": "growth", "label": "Change from one reading to the next"})
        if len(series) >= 2:
            (a, ga), (b, gb) = list(series.items())[:2]
            both = ga.set_index("year")["value"].to_frame("a").join(gb.set_index("year")["value"].to_frame("b"), how="inner")
            if len(both) >= 4:
                r = both["a"].corr(both["b"])
                found.append(f"{a} and {b} move together with correlation {r:+.2f} over {len(both)} shared years.")
            offers.append({"kind": "head_to_head", "label": f"{a} vs {b}", "things": [a, b]})
        return found, offers, chart, headline
    # Several readings of one thing that are not a series (different sources or estimates): show the spread.
    for thing, g in df.groupby("thing", sort=False):
        lows = g["low"].fillna(g["value"]).astype(float)
        highs = g["high"].fillna(g["value"]).astype(float)
        if len(g) >= 2 and highs.max() > lows.min():
            found.append(f"{thing}: sources give {nu(lows.min(), unit)} to {nu(highs.max(), unit)}.")
        elif len(g) == 1 and pd.notna(g["low"].iloc[0]):
            found.append(f"{thing}: stated as a range, {nu(g['low'].iloc[0], unit)} to {nu(g['high'].iloc[0], unit)}; "
                         f"the midpoint {nu(g['value'].iloc[0], unit)} is used.")
    latest = df.groupby("thing", sort=False).tail(1)
    if len(latest) >= 2:
        bars = pd.DataFrame({"label": latest["thing"].tolist(), "v": latest["value"].astype(float).tolist()})
        top, low = bars.loc[bars.v.idxmax()], bars.loc[bars.v.idxmin()]
        if low.v:
            found.append(f"{top.label} is {top.v / low.v:.2f}× {low.label} ({nu(top.v, unit)} vs {nu(low.v, unit)}; "
                         f"gap {nu(top.v - low.v, unit)}).")
        chart = charts.card("bars", measure, "Highest", n(top.v), [(r.label, n(r.v)) for r in bars.itertuples()],
                            bars=charts.bars(bars, "label", "v"), table=charts.table(bars))
        things = bars["label"].tolist()
        offers.append({"kind": "head_to_head", "label": " vs ".join(things[:2]), "things": things[:2]})
        offers += [_drill(t, measure) for t in (things[:2] if changes else [])]
    elif len(latest) == 1 and changes:
        offers.append(_drill(latest["thing"].iloc[0], measure))
    return found, offers, chart, headline


def _chart_offer(chart) -> dict | None:
    if not isinstance(chart, dict):
        return None
    kinds = [chart.get("kind")] + list(chart.get("views") or chart.get("options") or {})
    kinds = [k for k in dict.fromkeys(kinds) if k]
    return {"kind": "chart", "types": kinds} if kinds else None


def legacy(answer: dict) -> list[dict]:
    """The deeper questions older paths already offer, as analysis offers."""
    out = []
    for o in answer.get("offers") or []:
        if not isinstance(o, dict) or not o.get("question"):
            continue
        kind = {"trend": "drill", "compare": "head_to_head", "relate": "analysis", "spread": "analysis"}.get(o.get("kind"), "analysis")
        offer = {"kind": kind, "label": o.get("label") or o["question"], "question": o["question"]}
        if kind == "drill":
            offer["fetch"] = "the same measure for every year available"
        if kind == "analysis":
            offer["name"] = o.get("kind")
        out.append(offer)
    return out


def _dedupe(offers):
    seen, out = set(), []
    for o in offers:
        key = (o.get("kind"), o.get("label"), o.get("question"))
        if key not in seen:
            seen.add(key)
            out.append(o)
    return out


@timed("analyse")
def enrich(answer: dict, question: str, item, series_ok: bool | None = None) -> dict:
    """Answers read from pages: data table, analysis, chart, offers and the Tweak rows."""
    rows = answer.get("rows") or []
    df = frame(rows) if rows else pd.DataFrame()
    measures = {str(r.get("fact_measure") or getattr(item, "measure", "") or "value").casefold() for r in rows}
    units = set(df["unit"]) if not df.empty else set()
    periods = {r.get("fact_period") for r in rows if r.get("fact_period")}
    incompatible_periods = len(periods) > 1 and not wants_series(item)
    conflicting = False
    if not df.empty and df["thing"].nunique() > 1 and not (series_ok or wants_series(item) or df["from_table"].any()):
        conflicting = (df.groupby("thing")["value"].nunique().max() > 1 or df["date"].nunique() > 1)
    if rows and (len(df) != len(rows) or len(units) != 1 or len(measures) != 1 or incompatible_periods or conflicting):
        # Keep literal evidence visible, but never create a shared numeric axis
        # or adjustable dataset for incommensurable observations.
        answer.pop("chart", None)
        answer.pop("data", None)
        answer["next"] = None
        answer["analysis"] = {"findings": [], "offers": []}
        answer.setdefault("caveats", []).append("The observations have different measures, units, periods, or conflicting numeric values; no combined calculation or chart is shown.")
        return answer
    if df.empty:
        return attach(answer, question, item)
    unit = next(iter(units))
    answer["data"] = {"columns": ["thing", "date", "value", "unit", "source", "quote", "url", "low", "high", "raw_value"],
                      "rows": [[r.get("item", ""), r.get("date", ""), float(v), unit,
                                r.get("title", ""), r.get("quote", ""), r.get("url", ""),
                                float(lo) if pd.notna(lo) else None, float(hi) if pd.notna(hi) else None,
                                str(r.get("value", ""))]
                               for r, v, lo, hi in zip(rows, df["value"], df["low"], df["high"])]}
    measure = str(rows[0].get("fact_measure") or getattr(item, "measure", "") or "value").strip()
    if series_ok is None:
        # A trend needs one consistent source: a table read whole, or a question that asks for change over time.
        series_ok = bool(df["from_table"].any()) or wants_series(item)
    found, offers, chart, headline = analyse(df, question, item, measure, unit, series_ok)
    if headline:
        gap = (answer.get("layers") or {}).get("not_found") or []
        tail = (" Not found: " + answer["line"].split(" Not found: ", 1)[1]) if gap and " Not found: " in answer["line"] else ""
        answer["line"] = headline + tail
        if answer.get("layers"):
            answer["layers"]["headline"] = headline
    if chart:
        try:
            chart = recommend.recommend(chart, question)
        except Exception:
            pass
        answer["chart"] = chart
        if (o := _chart_offer(chart)):
            offers.insert(0, o)
    tidy = df[["thing", "date", "year", "value"]].rename(columns={"value": measure[:60] or "value"})
    answer["next"] = {"kind": "rows", "rows_id": adjust.ROWS.put({"frame": tidy, "units": {tidy.columns[-1]: unit} if unit else {},
                                                                  "numeric": tidy.columns[-1]})}
    answer["analysis"] = {"findings": found[:10], "offers": _dedupe(offers + legacy(answer))[:10]}
    return answer


NUMBER = re.compile(r"\d")


@timed("analyse")
def attach(answer: dict, question: str, item) -> dict:
    """Any other answered result with a number (catalogue lookup, quoted passage, calculation, reference):
    analyse its table if it has one, and always return offers."""
    if answer.get("status") != "answered" or "analysis" in answer:
        return answer
    if not NUMBER.search(str(answer.get("line") or "")):
        return answer
    found, offers = [], []
    measure = ((getattr(item, "measure", "") or "value").strip()) if item else "value"
    t = answer.get("table") or {}
    cols, rows = t.get("columns") or [], t.get("rows") or []
    if cols and rows:
        try:
            df0 = pd.DataFrame(rows, columns=cols)
            numeric = (answer.get("next") or {}).get("numeric")
            if numeric not in df0.columns:
                numeric = next((c for c in reversed(cols) if c not in TIME_COLS
                                and pd.to_numeric(df0[c], errors="coerce").notna().mean() > 0.8), None)
            tc = next((c for c in cols if c in TIME_COLS), None)
            label = next((c for c in cols if c not in (numeric, tc) and df0[c].astype(str).str.contains(r"[A-Za-z]").all()), None)
            if numeric and ("unit" not in df0.columns or df0["unit"].map(lambda v: _unit(str(v))).nunique() == 1):
                unit = _unit(str(df0["unit"].iloc[0])) if "unit" in df0.columns and df0["unit"].nunique() == 1 else ""
                df = pd.DataFrame({"thing": df0[label].astype(str) if label else measure,
                                   "date": df0[tc].astype(str) if tc else "",
                                   "year": df0[tc].astype(str).map(year_of) if tc else None,
                                   "value": pd.to_numeric(df0[numeric], errors="coerce"),
                                   "low": None, "high": None, "unit": unit, "source": "",
                                   "from_table": True}).dropna(subset=["value"])
                if not df.empty:
                    found, offers, chart, _ = analyse(df, question, item, measure, unit, series_ok=True)
                    if chart and not answer.get("chart"):
                        answer["chart"] = chart
                    answer.setdefault("data", {"columns": cols, "rows": rows})
        except Exception:
            found, offers = [], []
    if (o := _chart_offer(answer.get("chart"))):
        offers.insert(0, o)
    if answer.get("adjust") or answer.get("next"):
        offers.append({"kind": "tweak", "what": "inputs" if answer.get("adjust") else "rows",
                       "label": "Change the numbers" if answer.get("adjust") else "Filter, change period or measure"})
    offers += legacy(answer)
    if not offers and item:
        names = [e.name for e in getattr(item, "entities", []) if getattr(e, "named", False)][:1]
        if names and not (set(measure.lower().split()) & FIXED):
            offers.append(_drill(names[0], measure))
    answer["analysis"] = {"findings": found[:10], "offers": _dedupe(offers)[:10]}
    return answer
