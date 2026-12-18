"""Default view per data shape. Python computes every number; the page only draws.

over time                → line      (value per time point, mean when points repeat)
entities with attributes → head-to-head (each measure side by side for 2–4 entities)
counts by category       → bars      (one bar per category)
rankings                 → leaderboard
events                   → how often + under what conditions
"""
from __future__ import annotations

import re
from typing import Literal

import pandas as pd
from statsmodels.stats.proportion import proportion_confint

from pydantic import Field

from contract import Model
from sources import ranking
from textdata.units import threshold_from_question
from . import DAYS, MEASURES, describe_columns, human, infer_shapes, nice
from .calendar import calendar_columns

VIEWS = {"over time": "line", "entities with attributes": "head_to_head",
         "counts by category": "bars", "rankings": "leaderboard", "events": "events"}
MAX_POINTS = 400


class ViewRequest(Model):
    question: str | None = Field(None, max_length=400)
    numeric: str | None = Field(None, max_length=80)
    view: Literal["line", "head_to_head", "bars", "leaderboard", "events"] | None = None

MAX_BARS = 24


def _wilson(k: int, n: int) -> list[float] | None:
    if n <= 0:
        return None
    lo, hi = proportion_confint(k, n, alpha=0.05, method="wilson")
    return [float(lo), float(hi)]


def _measure(cols, prefer=None):
    names = [c["name"] for c in cols if c["type"] in MEASURES and not c.get("derived")]
    return prefer if prefer in names else (names[0] if names else None)


def _time_key(series: pd.Series):
    """Sortable key for dates, years, months or weekday names."""
    text = series.astype(str).str.strip()
    low = text.str.lower()
    if low.str[:3].isin([d[:3] for d in DAYS]).all():
        return low.str[:3].map({d[:3]: i for i, d in enumerate(DAYS)})
    return text


def line(df, cols, value):
    times = [c for c in cols if c["type"] == "date/time" and not c.get("derived")] or \
            [c for c in cols if c["weekday"]]
    if not times or not value:
        return None
    # Prefer the finest time column (most distinct values).
    t = max(times, key=lambda c: c["levels"])["name"]
    frame = pd.DataFrame({"t": df[t].astype(str).str.strip(), "y": pd.to_numeric(df[value], errors="coerce")}).dropna()
    if frame.empty:
        return None
    frame["k"] = _time_key(frame["t"])
    grouped = frame.groupby(["k", "t"], sort=True)["y"].agg(["mean", "count"]).reset_index().sort_values("k")
    points = [{"t": str(r["t"]), "y": float(r["mean"]), "n": int(r["count"])} for r in grouped.to_dict("records")]
    if len(points) > MAX_POINTS:
        step = len(points) / MAX_POINTS
        points = [points[int(i * step)] for i in range(MAX_POINTS)] + [points[-1]]
    first, last = points[0], points[-1]
    return {"view": "line", "x": t, "y": value, "points": points,
            "aggregated": bool(grouped["count"].gt(1).any()),
            "summary": f"{human(value)} went from {first['y']:.4g} ({first['t']}) to {last['y']:.4g} ({last['t']}) "
                       f"across {len(grouped)} time points."}


def head_to_head(df, cols, value, group=None):
    choices = [c for c in cols if c["type"] in ("category", "place", "yes/no", "text")
               and 2 <= c["levels"] <= 4 and not c.get("derived")]
    if group:
        choices.sort(key=lambda c: c["name"] != group)
    if not choices:
        return None
    g = choices[0]["name"]
    labels = [str(v) for v in df[g].dropna().astype(str).unique()]
    measures = [c for c in cols if c["type"] in MEASURES and not c.get("derived") and c["name"] != g]
    measures.sort(key=lambda c: c["name"] != value)
    rows = []
    for c in measures[:6]:
        x = pd.to_numeric(df[c["name"]], errors="coerce")
        sides = []
        for lab in labels:
            v = x[df[g].astype(str) == lab].dropna()
            sides.append({"label": lab, "mean": float(v.mean()) if len(v) else None, "n": int(len(v))})
        valid = [s for s in sides if s["mean"] is not None]
        leader = max(valid, key=lambda s: s["mean"])["label"] if len(valid) >= 2 and \
            len({s["mean"] for s in valid}) > 1 else None
        rows.append({"measure": c["name"], "label": human(c["name"], c["unit"]), "unit": c["unit"],
                     "sides": sides, "higher": leader})
    if not rows:
        return None
    return {"view": "head_to_head", "group": g, "entities": labels, "rows": rows,
            "summary": f"Average of each measure for {' vs '.join(labels)} (higher is not always better)."}


def bars(df, cols, value):
    keyed = [c for c in cols if c["type"] in ("category", "place") and not c.get("derived")]
    if not keyed:
        return None
    k = max(keyed, key=lambda c: (c["levels"] == len(df), -c["levels"]))["name"]
    if value and df[k].astype(str).is_unique:
        frame = pd.DataFrame({"label": df[k].astype(str), "count": pd.to_numeric(df[value], errors="coerce")}).dropna()
        what = value
    else:
        counts = df[k].astype(str).value_counts()
        frame = pd.DataFrame({"label": counts.index, "count": counts.values})
        what = "rows"
    frame = frame.sort_values("count", ascending=False)
    shown = frame.head(MAX_BARS)
    return {"view": "bars", "category": k, "measure": what,
            "bars": [{"label": str(r["label"]), "count": float(r["count"])} for r in shown.to_dict("records")],
            "hidden": int(len(frame) - len(shown)),
            "summary": f"{len(frame)} {human(k)} values, largest first."}


def events(df, cols, value, threshold=None, direction="above", unit=None, phrase=None):
    outcomes = [c for c in cols if c["type"] == "yes/no" and not c.get("derived")]
    if outcomes:
        o = outcomes[0]["name"]
        raw = df[o].astype(str).str.strip().str.lower()
        hit = raw.isin(["1", "1.0", "yes", "true", "y"])
        valid = df[o].notna()
        event = f"{human(o)} = yes"
    elif value:
        x = pd.to_numeric(df[value], errors="coerce")
        valid = x.notna()
        cut = threshold if threshold is not None else nice(float(x.median()))
        hit = (x > cut) if direction == "above" else (x < cut)
        event = (f"{human(value, unit)} {phrase}" if phrase else
                 f"{human(value, unit)} {'above' if direction == 'above' else 'below'} {cut:g}{' ' + unit if unit else ''}")
    else:
        return None
    n, k = int(valid.sum()), int((hit & valid).sum())
    conditions = []
    for c in cols:
        if c["type"] not in ("category", "place", "yes/no") or not 2 <= c["levels"] <= 12:
            continue
        if outcomes and c["name"] == outcomes[0]["name"]:
            continue
        levels = []
        if int(df[c["name"]].dropna().astype(str).value_counts().max()) < 2:
            continue  # one row per level says nothing about conditions
        for lab in [str(v) for v in df[c["name"]].dropna().astype(str).unique()]:
            m = valid & (df[c["name"]].astype(str) == lab)
            gn, gk = int(m.sum()), int((hit & m).sum())
            levels.append({"label": lab, "n": gn, "k": gk, "rate": gk / gn if gn else None,
                           "ci": _wilson(gk, gn), "small": gn < 5})
        conditions.append({"column": c["name"], "label": human(c["name"]), "derived": bool(c.get("derived")),
                           "levels": levels})
    conditions.sort(key=lambda c: (c["derived"], -max((l["rate"] or 0) for l in c["levels"]) +
                                   min((l["rate"] or 0) for l in c["levels"])))
    return {"view": "events", "event": event, "n": n, "k": k, "rate": k / n if n else None,
            "ci": _wilson(k, n), "conditions": conditions[:4],
            "summary": f"{event}: {k} of {n} rows." + (" Conditions with fewer than 5 rows are marked." if any(
                l["small"] for c in conditions[:4] for l in c["levels"]) else "")}


def pick(shapes: list[str], question: str | None) -> list[str]:
    q = (question or "").lower()
    order = [VIEWS[s] for s in shapes if s in VIEWS]
    wanted = None
    if re.search(r"\b(chance|probability|how often|likely|odds)\b", q):
        wanted = "events"
    elif re.search(r"\b(vs|versus|than|compare|better|worse)\b", q):
        wanted = "head_to_head"
    elif re.search(r"\b(trend|over time|over the|since|lately|growing|falling)\b", q):
        wanted = "line"
    if wanted:
        order = [wanted] + [v for v in order if v != wanted]
    return list(dict.fromkeys(order + ["head_to_head", "events", "bars"]))


def default_view(df: pd.DataFrame, units: dict, question: str | None = None, numeric: str | None = None,
                 threshold: float | None = None, direction: str = "above", view: str | None = None) -> dict:
    if ranking.is_ranking(df) and view in (None, "leaderboard"):
        board = ranking.leaderboard(df, units, question)
        return {**board, "shape": "rankings",
                "summary": f"{len(board['rows'].get(board['window']) or [])} currencies ranked against the {board['base_name']}."}
    data, derived = calendar_columns(df)
    cols = describe_columns(data, units or {}, {})
    for c in cols:
        c["derived"] = c["name"] in derived
    shapes = [s["shape"] for s in infer_shapes(df, describe_columns(df, units or {}, {}))]
    value = _measure(cols, numeric)
    phrase = None
    if value and question and threshold is None:
        found = threshold_from_question(question, (units or {}).get(value))
        if found:
            threshold, direction, phrase = found
    order = [view] if view else pick(shapes, question)
    for view in order:
        if view == "line":
            out = line(df, [c for c in cols if not c["derived"]], value)
        elif view == "head_to_head":
            out = head_to_head(df, [c for c in cols if not c["derived"]], value)
        elif view == "bars":
            out = bars(df, [c for c in cols if not c["derived"]], value)
        elif view == "events":
            out = events(data, cols, value, threshold, direction, (units or {}).get(value), phrase)
        else:
            out = None
        if out:
            shape = next((s for s, v in VIEWS.items() if v == view), view)
            return {**out, "shape": shape, "unit": (units or {}).get(value)}
    return {"view": "none", "shape": shapes[0] if shapes else None,
            "summary": ("This table has no shape for that view." if view else
                        "No chart fits this table: it needs a number to measure or a category to count.")}
