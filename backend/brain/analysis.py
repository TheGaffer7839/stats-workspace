"""FLOW steps 5-8 for answers read from pages: keep the full verified data, run Python analysis on it,
and return what the analysis found plus what can be charted, tweaked, drilled into or compared."""
from __future__ import annotations

import math

import pandas as pd
from scipy import stats as sstats

from . import adjust, charts, recommend
from .tables import number_of, year_of


def frame(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        v = number_of(r.get("value", ""))
        if v is None or not math.isfinite(v):
            continue
        out.append({"thing": r.get("item") or r.get("title") or "value", "date": r.get("date") or "",
                    "year": year_of(r.get("date") or ""), "value": v, "unit": r.get("unit") or "",
                    "source": r.get("title") or ""})
    return pd.DataFrame(out)


def n(x) -> str:
    return charts.number(float(x))


def _series(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    dated = df.dropna(subset=["year"])
    out = {}
    for thing, g in dated.groupby("thing", sort=False):
        g = g.sort_values("year").drop_duplicates("year", keep="last")
        if len(g) >= 3:
            out[thing] = g
    return out


def _trend(thing: str, g: pd.DataFrame, measure: str) -> tuple[list[str], list[dict]]:
    first, last = g.iloc[0], g.iloc[-1]
    change = last.value - first.value
    pct = change / first.value * 100 if first.value else None
    years = int(last.year - first.year)
    found = [f"{thing}: {n(first.value)} in {int(first.year)} to {n(last.value)} in {int(last.year)} "
             f"({'+' if change >= 0 else ''}{n(change)}" + (f", {pct:+.1f}%" if pct is not None else "") + ")."]
    if years > 0 and first.value > 0 and last.value > 0:
        found.append(f"{thing}: average change {((last.value / first.value) ** (1 / years) - 1) * 100:+.2f}% a year.")
    hi, lo = g.loc[g.value.idxmax()], g.loc[g.value.idxmin()]
    found.append(f"{thing}: highest {n(hi.value)} ({int(hi.year)}), lowest {n(lo.value)} ({int(lo.year)}).")
    steps = g.set_index("year")["value"].diff().dropna()
    offers = []
    if len(steps):
        jump = steps.abs().idxmax()
        found.append(f"{thing}: biggest change between readings was {'+' if steps[jump] >= 0 else ''}{n(steps[jump])}, up to {int(jump)}.")
        offers.append({"kind": "drill", "label": f"{thing} in {int(jump)}, month by month",
                       "question": f"{measure} of {thing} in {int(jump)} by month",
                       "fetch": f"monthly {measure} for {thing} in {int(jump)}"})
    if len(g) >= 4:
        fit = sstats.linregress(g["year"].astype(float), g["value"].astype(float))
        direction = ("rising" if fit.slope > 0 else "falling") if fit.pvalue < 0.05 else "no clear straight-line trend"
        found.append(f"{thing}: {direction} (fitted {'+' if fit.slope >= 0 else ''}{n(fit.slope)} a year, r² {fit.rvalue ** 2:.2f}).")
    return found, offers


# Measures of a fixed physical thing do not change over time; no "over time" drill-down for them.
FIXED = {"height", "tall", "elevation", "altitude", "length", "long", "area", "depth", "deep", "distance",
         "diameter", "radius", "size", "width", "mass", "coastline", "volume", "span"}


def enrich(answer: dict, question: str, item) -> dict:
    rows = answer.get("rows") or []
    if not rows:
        return answer
    answer["data"] = {"columns": ["thing", "date", "value", "unit", "source", "quote", "url"],
                      "rows": [[r.get("item", ""), r.get("date", ""), r.get("value", ""), r.get("unit", ""),
                                r.get("title", ""), r.get("quote", ""), r.get("url", "")] for r in rows]}
    df = frame(rows)
    if df.empty:
        return answer
    measure = (getattr(item, "measure", "") or "value").strip()
    changes = not (set(measure.lower().replace("-", " ").split()) & FIXED)
    unit = next((u for u in df["unit"] if u), "") or (getattr(item, "unit", "") or "")
    found, offers, chart = [], [], None
    series = _series(df)
    if series:
        first_thing, g = next(iter(series.items()))
        made = charts.series(pd.DataFrame({"Year": g["year"].astype(int), measure: g["value"].astype(float)}),
                             measure, unit or None, ordered_by="Year")
        chart = made["chart"] if made else None
        for thing, g in series.items():
            f, o = _trend(thing, g, measure)
            found += f
            offers += o[:1]
        # The headline for a series is written by Python from the analysis, not by the model.
        heads = []
        for thing, g in list(series.items())[:3]:
            a, b = g.iloc[0], g.iloc[-1]
            pct = (b.value - a.value) / a.value * 100 if a.value else None
            heads.append(f"{thing}: {n(a.value)} in {int(a.year)} to {n(b.value)} in {int(b.year)}"
                         + (f" ({pct:+.1f}%)" if pct is not None else ""))
        gap = (answer.get("layers") or {}).get("not_found") or []
        headline = "; ".join(heads) + "."
        answer["line"] = headline + (" " + answer["line"].split(" Not found: ", 1)[1].join(["Not found: ", ""]) if gap and " Not found: " in answer["line"] else "")
        if answer.get("layers"):
            answer["layers"]["headline"] = headline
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
    latest = df.dropna(subset=["value"]).groupby("thing", sort=False).tail(1)
    if len(latest) >= 2 and not series:
        bars = pd.DataFrame({"label": latest["thing"].tolist(), "v": latest["value"].astype(float).tolist()})
        top, low = bars.loc[bars.v.idxmax()], bars.loc[bars.v.idxmin()]
        if low.v:
            found.append(f"{top.label} is {top.v / low.v:.2f}× {low.label} ({n(top.v)} vs {n(low.v)}; gap {n(top.v - low.v)}).")
        chart = charts.card("bars", measure, "Highest", n(top.v), [(r.label, n(r.v)) for r in bars.itertuples()],
                            bars=charts.bars(bars, "label", "v"), table=charts.table(bars))
        things = bars["label"].tolist()
        offers.append({"kind": "head_to_head", "label": " vs ".join(things[:2]), "things": things[:2]})
        for t in (things[:2] if changes else []):
            offers.append({"kind": "drill", "label": f"{t} over time", "question": f"how has the {measure} of {t} changed over the last 10 years",
                           "fetch": f"yearly {measure} for {t}"})
    elif len(latest) == 1 and not series and changes:
        t = latest["thing"].iloc[0]
        offers.append({"kind": "drill", "label": f"{t} over time", "question": f"how has the {measure} of {t} changed over the last 10 years",
                       "fetch": f"yearly {measure} for {t}"})
    if chart:
        try:
            chart = recommend.recommend(chart, question)
        except Exception:
            pass
        answer["chart"] = chart
        kinds = [chart.get("kind")] + [k for k in (chart.get("views") or chart.get("options") or {})] if isinstance(chart, dict) else []
        offers.insert(0, {"kind": "chart", "types": [k for k in dict.fromkeys(kinds) if k]})
    # Tweak: the Adjust panel works on the same rows, held in memory for this answer only.
    tidy = df[["thing", "date", "year", "value"]].rename(columns={"value": measure[:60] or "value"})
    answer["next"] = {"kind": "rows", "rows_id": adjust.ROWS.put({"frame": tidy, "units": {tidy.columns[-1]: unit} if unit else {},
                                                                  "numeric": tidy.columns[-1]})}
    answer["analysis"] = {"findings": found[:10], "offers": offers[:10]}
    return answer
