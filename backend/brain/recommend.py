"""Choose only displays that the question and verified observations support."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import charts

SHARES = re.compile(
    r"\b(share[s]?|breakdown|composition|mix|split|allocation|parts?|proportions?|accounts? for)\b",
    re.IGNORECASE,
)
RANK = re.compile(
    r"\b(rank\w*|top|bottom|highest|lowest|largest|smallest|most|least|best|worst|fewest)\b",
    re.IGNORECASE,
)
SPREAD = re.compile(
    r"\b(spread|distribution|distributed|quartiles?|median|box plot)\b", re.IGNORECASE
)


@lru_cache
def outlines():
    return json.loads(Path(__file__).with_name("world.json").read_text())


def geography(frame, label, col):
    if "iso3" not in frame or not frame.iso3.is_unique or len(frame) < 8:
        return None
    shapes = outlines()
    matched = frame[frame.iso3.isin(shapes)]
    if len(matched) < max(8, len(frame) * 0.75) or matched[col].nunique() < 3:
        return None
    # Equal-frequency bands retain contrast for skewed measures.
    ranks = matched[col].rank(pct=True, method="average")
    values = {
        r.iso3: {
            "label": str(r[label]),
            "display": charts.number(r[col]),
            "band": math.ceil(p * 5) - 1,
        }
        for (_, r), p in zip(matched.iterrows(), ranks)
    }
    return {
        "kind": "map",
        "regions": [dict(path=v, **values.get(k, {})) for k, v in shapes.items()],
        "low": charts.number(matched[col].min()),
        "high": charts.number(matched[col].max()),
        "coverage": f"{len(matched)} of {len(frame)} locations mapped",
    }


def choose(c, options, primary):
    base = {k: c[k] for k in ("title", "value", "label", "details", "table")}
    return dict(
        base,
        **options[primary],
        alternatives=[v for k, v in options.items() if k != primary],
    )


def short(name):
    return re.sub(r"\s*\([^()]*\)\s*$", "", name).strip() or name


def grouped(plot):
    """Equal-sized groups along x with the median of y in each, as bars. None when x has too few distinct values."""
    frame = pd.DataFrame(plot["points"])
    n = 4 if len(frame) >= 40 else 3 if len(frame) >= 15 else 0
    if not n:
        return None
    # Tied x values always share a group, so no place is put above another with the same reading.
    cut = pd.qcut(frame.x, n, duplicates="drop")
    if cut.cat.categories.size != n or cut.value_counts().min() < 0.6 * len(frame) / n:
        return None
    names = ["Lowest", "Low", "High", "Highest"] if n == 4 else ["Lowest", "Middle", "Highest"]
    g = frame.groupby(cut, observed=True).agg(lo=("x", "min"), hi=("x", "max"), v=("y", "median")).reset_index(drop=True)
    edges = charts.tidy([*g.lo, *g.hi])
    g["label"] = [
        f"{name} ({lo} to {hi})" for name, lo, hi in zip(names, edges[:n], edges[n:])
    ]
    bars = [dict(b, display=d) for b, d in zip(charts.bars(g, "label", "v"), charts.tidy(g.v))]
    return {"kind": "bars", "bars": bars}


def recommend(c, question):
    if not c or "why" in c:
        return c
    kind = c["kind"]
    options = {}

    def add(plot, why):
        options[plot["kind"]] = dict(plot, why=why)

    plot = {
        k: v
        for k, v in c.items()
        if k not in ("title", "value", "label", "details", "table", "geo", "percent")
    }
    rows = c["table"]["rows"]
    if kind in ("bars", "pair"):
        frame = pd.DataFrame(rows, columns=["label", "v"])
        pair = len(frame) == 2 and (
            kind == "pair"
            or bool(re.search(r"\b(compare|versus|vs|gap)\b", question, re.IGNORECASE))
        )
        whole = (
            (c.get("percent") or "%" in c["title"] or "percent" in c["title"].lower())
            and SHARES.search(question)
            and "geo" not in c
        )
        complete = (
            whole
            and frame.label.is_unique
            and frame.v.min() >= 0
            and math.isclose(math.fsum(frame.v), 100, abs_tol=1e-7)
        )
        if whole and not complete:
            reason = "These shares do not form a complete whole, so bars show each separately."
        elif c.get("geo") is None and "geo" in c:
            reason = "Map coverage is limited, so bars keep the places comparable."
        else:
            reason = "Sorted bars make the order and gaps easy to compare."
        ordered = (
            frame
            if frame.v.is_monotonic_increasing and RANK.search(question)
            else frame.sort_values("v", ascending=False, kind="stable")
        )
        data = charts.bars(ordered.head(6) if not whole else ordered, "label", "v")
        add({"kind": "bars", "bars": data}, reason)
        add({"kind": "dots", "bars": data}, "Dots compare values on a shared scale.")
        kind = "bars"
        if pair and not whole:
            add(
                {"kind": "pair", "bars": data, "view": c.get("view")},
                "Two values in the same unit can be compared side by side.",
            )
            kind = "pair"
        if complete:
            slices = ordered[ordered.v > 0]
            if len(slices) > 6:
                slices = pd.concat(
                    [
                        slices.iloc[:5],
                        pd.DataFrame(
                            [{"label": "Other", "v": math.fsum(slices.v.iloc[5:])}]
                        ),
                    ]
                )
            if len(slices) > 1:
                add(
                    {
                        "kind": "donut",
                        "slices": [
                            {
                                "label": r.label,
                                "value": r.v,
                                "offset": math.fsum(slices.v.iloc[:i]),
                                "display": charts.number(r.v) + "%",
                            }
                            for i, r in enumerate(slices.itertuples())
                        ],
                    },
                    "These shares add to 100%, so each slice shows part of the whole.",
                )
                kind = "donut"
        if c.get("geo"):
            add(
                c["geo"],
                "Country shading reveals regional patterns in the reported values.",
            )
            if not RANK.search(question) or re.search(
                r"\bmap\b", question, re.IGNORECASE
            ):
                kind = "map"
    elif kind == "histogram":
        add(plot, "Bins show how often each range occurs.")
        x = np.array([r[1] for r in rows])
        if np.ptp(x):
            marks = [
                {
                    "label": k,
                    "display": charts.number(v),
                    "position": float(100 * (v - x.min()) / np.ptp(x)),
                }
                for k, v in zip(
                    ("Min", "Q1", "Median", "Q3", "Max"),
                    np.percentile(x, [0, 25, 50, 75, 100]),
                )
            ]
            add(
                {"kind": "box", "marks": marks},
                "The box shows the middle half, with whiskers to the extremes.",
            )
            if re.search(r"\b(quartiles?|box plot|median)\b", question, re.IGNORECASE):
                kind = "box"
        if "geo" in c:
            frame = pd.DataFrame(rows, columns=["place", "v"]).sort_values(
                "v", ascending=False
            )
            add(
                {"kind": "bars", "bars": charts.bars(frame.head(6), "place", "v")},
                "Sorted bars compare the six highest reporting locations.",
            )
            if c["geo"]:
                add(
                    c["geo"],
                    "Country shading reveals regional patterns in the reported values.",
                )
            if re.search(
                r"\b(map|geographic\w*|spatial\w*)\b", question, re.IGNORECASE
            ):
                kind = "map" if c["geo"] else "bars"
    elif kind == "scatter":
        add(plot, "Paired measurements show association around a fitted line.")
        add(
            dict(plot, kind="points"),
            "Raw pairs reveal clusters without the fitted line.",
        )
        groups = grouped(plot)
        if groups:
            add(
                groups,
                f"Groups: {short(plot['x'])}. Bars: median {short(plot['y'])}.",
            )
            # Bars are the easy read; dots stay one tap away, and lead when the question is about the fit itself.
            if not re.search(r"\b(correlat\w*|regress\w*|scatter\w*|outliers?)\b", question, re.IGNORECASE):
                kind = "bars"
    elif kind == "line":
        add(plot, "Ordered dates show the direction of change.")
        if len(rows) <= 31:
            add(
                {
                    "kind": "bars",
                    "bars": charts.bars(
                        pd.DataFrame(rows, columns=["t", "v"]), "t", "v"
                    ),
                },
                "Chronological bars compare individual periods.",
            )
        if min(r[1] for r in rows) >= 0:
            add(
                dict(
                    kind="area", **tracks(pd.DataFrame(rows, columns=["date", "value"]))
                ),
                "A filled trend emphasizes the level over time.",
            )
    elif kind == "steps":
        add(plot, "Each step follows the inputs used in the calculation.")
        add({"kind": "figure"}, "One result summarizes this calculation.")
        if len(rows) == 1:
            kind = "figure"
    elif kind == "figure":
        add(plot, "A single verified value answers this question.")
    else:
        return c
    return choose(c, options, kind)


def tracks(df):
    matrix = df.iloc[:, 1:].to_numpy(dtype=float)
    lo, hi = min(0, matrix.min()), max(0, matrix.max())
    span = hi - lo or 1
    times = df.iloc[:, 0].astype(str).tolist()
    series = []
    for label, values in zip(df.columns[1:], matrix.T):
        series.append(
            {
                "label": label,
                "last": charts.number(values[-1]),
                "points": [
                    {
                        "x": 100 * i / (len(times) - 1),
                        "y": 100 * (hi - v) / span,
                        "display": charts.number(v),
                    }
                    for i, v in enumerate(values)
                ],
            }
        )
    return {
        "series": series,
        "times": times,
        "high": charts.number(hi),
        "low": charts.number(lo),
    }


def timeline(df, question, percent):
    payload = tracks(df)
    options = {
        "multiples": dict(
            kind="multiples",
            why="Separate panels keep overlapping trends readable on the same scale.",
            **payload,
        ),
        "lines": dict(
            kind="lines",
            why="A shared timeline compares changes between series.",
            **payload,
        ),
    }
    kind = "multiples" if len(payload["series"]) >= 3 else "lines"
    values = df.iloc[:, 1:]
    totals = values.sum(axis=1)
    last = df.iloc[-1]
    leader = values.iloc[-1].idxmax()
    if (
        SHARES.search(question)
        and values.min().min() >= 0
        and totals.max() > 0
        and (not percent or all(math.isclose(t, 100, abs_tol=1e-7) for t in totals))
    ):
        stacks = [
            {
                "label": str(t),
                "parts": [
                    {
                        "label": k,
                        "height": 100 * v / totals.max(),
                        "display": charts.number(v) + ("%" if percent else ""),
                    }
                    for k, v in row.items()
                ],
            }
            for t, (_, row) in zip(payload["times"], values.iterrows())
        ]
        kind = "stacked"
        options[kind] = {
            "kind": kind,
            "stacks": stacks,
            "why": "Stacked periods show how each part contributes over time.",
        }
    c = charts.card(
        kind,
        " · ".join([str(df.columns[0]), "Shares (%)" if percent else "Trends"]),
        leader,
        charts.number(last[leader]) + ("%" if percent else ""),
        [
            (
                k + " change",
                charts.number(last[k] - df[k].iloc[0]) + (" pp" if percent else ""),
            )
            for k in values
        ],
        table=charts.table(df),
    )
    return choose(c, options, kind)


def supplied_chart(question):
    """Read a short delimited table or labeled shares, never infer missing cells."""
    prompt, sep, body = question.partition("?")
    if not sep or not body.strip():
        return None
    parts = [
        p.strip() for p in re.split(r"[;\n]", body.strip().rstrip(".")) if p.strip()
    ]
    if len(parts) == 1:
        pairs = [
            re.fullmatch(r"([^,%:]+?)\s*:?\s+(-?\d+(?:\.\d+)?)%", s.strip())
            for s in parts[0].split(",")
        ]
        if len(pairs) < 2 or not all(pairs) or not SHARES.search(prompt):
            return None
        header = ["Category", "Share (%)"]
        rows = [[m[1], m[2] + "%"] for m in pairs]
    else:
        header, *rows = [[s.strip() for s in re.split(r"[,\t]", p)] for p in parts]
    if (
        not 2 <= len(header) <= 9
        or len(set(header)) != len(header)
        or len(rows) < 2
        or any(len(r) != len(header) or not all(r) for r in rows)
    ):
        return None
    raw = [v for r in rows for v in r[1:]]
    percent = all(v.endswith("%") for v in raw)
    if any(
        not re.fullmatch(r"[+-]?\d+(?:\.\d+)?" + ("%" if percent else ""), v)
        for v in raw
    ):
        return None
    df = pd.DataFrame(
        [[r[0], *[float(v.removesuffix("%")) for v in r[1:]]] for r in rows],
        columns=header,
    )
    key, col = header[:2]
    if (
        not df[key].is_unique
        or not np.isfinite(df.iloc[:, 1:]).all().all()
        or df.iloc[:, 1:].abs().max().max() > 1e100
    ):
        return None
    if (
        len(header) == 3
        and re.search(
            r"\b(related|relationship|correlat\w*|association)\b", prompt, re.IGNORECASE
        )
        or len(header) == 2
        and SPREAD.search(prompt)
    ):
        try:
            result = charts.statistics(
                df, header[1:], header[1:], key, "Your observations"
            )
        except ValueError:
            return None
        return recommend(result["chart"], prompt)
    if key.lower() in ("year", "month", "date", "week", "quarter", "day", "time"):
        import calendar

        dates = pd.to_datetime(df[key], format="ISO8601", errors="coerce")
        if dates.isna().any():
            months = {
                m.lower(): i
                for names in (calendar.month_abbr, calendar.month_name)
                for i, m in enumerate(names)
            }
            dates = df[key].str.lower().map(months)
        if dates.isna().any() or dates.duplicated().any():
            return None
        df = df.loc[dates.sort_values().index]
        if len(header) > 2:
            return timeline(df, prompt, percent)
        else:
            fact = charts.series(
                df, col, col + " (%)" if percent else col, ordered_by=key
            )
            if not fact:
                return None
            return recommend(fact["chart"], prompt)
    elif len(header) == 2:
        ordered = df.sort_values(
            col,
            ascending=bool(
                re.search(r"\b(lowest|smallest|fewest|least)\b", prompt, re.IGNORECASE)
            ),
        )
        first = ordered.iloc[0]
        suffix = "%" if percent else ""
        c = charts.card(
            "bars",
            col,
            str(first[key]),
            charts.number(first[col]) + suffix,
            [
                ("Categories", len(df)),
                ("Minimum", charts.number(df[col].min())),
                ("Maximum", charts.number(df[col].max())),
            ],
            table=charts.table(ordered),
            percent=percent,
        )
        c = recommend(c, prompt)
    else:
        return None
    return c
