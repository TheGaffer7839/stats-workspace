"""Answer graphics are summaries of the same observations as the answer."""

import math
import re

import numpy as np
import pandas as pd
from pydantic import Field
from scipy import stats

from advanced import views
from contract import Model
from llm.client import structured
from sources import _today, fetch_entry, get_entry, public
from sources.public_data import INDICATORS

from . import quick
from .source import _clean_params, cards

ANALYTIC = ("relationship", "distribution")


def table(df):
    frame = df.astype(object)
    return {
        "columns": list(frame.columns),
        "rows": frame.where(frame.notna(), None).values.tolist(),
    }


def number(v):
    if 0 < abs(v) < 0.0001:
        return f"{v:.4g}"
    digits = 2 if abs(v) >= 100 else 5
    return f"{v:,.{digits}f}".rstrip("0").rstrip(".")


def card(kind, title, label, value, details, **extra):
    return dict(
        kind=kind,
        title=title,
        label=label,
        value=str(value),
        details=[{"label": k, "value": str(v)} for k, v in details],
        **extra,
    )


def series(df, column, unit, *, ordered_by=None):
    t = ordered_by or quick.time_column(df)
    if not t or t == column or df[t].duplicated().any():
        return None
    data = df[[t, column]].replace([np.inf, -np.inf], np.nan).dropna()
    if not ordered_by:
        data = data.sort_values(t)
    if len(data) < 2:
        return None
    line = views.line(
        data, [{"name": t, "type": "date/time", "levels": len(data)}], column
    )
    if ordered_by:
        # The caller has parsed calendar labels such as Jan, Feb, Mar.
        line["points"] = [
            dict(t=str(k), y=float(v), n=1)
            for k, v in data.itertuples(index=False, name=None)
        ]
    first, last = line["points"][0], line["points"][-1]
    change = last["y"] - first["y"]
    line.update(dataset_id="quick-line", summary="", shape="over time", unit=unit)
    metric = column.replace("_", " ")
    text = f"{unit or metric} went from {number(first['y'])} to {number(last['y'])} between {first['t']} and {last['t']}."
    chart = card(
        "line",
        unit or metric,
        "Change",
        ("+" if change > 0 else "") + number(change),
        [
            ("First", number(first["y"])),
            ("Latest", number(last["y"])),
            ("Low", number(data[column].min())),
            ("High", number(data[column].max())),
            ("Observations", len(data)),
        ],
        view=line,
        table=table(data),
    )
    return {
        "kind": "series",
        "value": last["y"],
        "column": column,
        "line": text,
        "rows": [data.iloc[-1]],
        "chart": chart,
    }


def bars(frame, label, column):
    lo = min(0, float(frame[column].min()))
    hi = max(0, float(frame[column].max()))
    scale = hi - lo or 1
    return [
        {
            "label": str(r[label]),
            "display": number(r[column]),
            "start": 100 * (min(0, r[column]) - lo) / scale,
            "width": 100 * abs(r[column]) / scale,
            "zero": -100 * lo / scale,
            "highlight": bool(r[column] == frame[column].iloc[0]),
        }
        for _, r in frame.iterrows()
    ]


def decorate(fact, units, item):
    if not fact or "chart" in fact or not fact.get("rows"):
        return fact
    rows = pd.DataFrame(fact["rows"])
    col = fact["column"]
    unit = units.get(col) or item.unit or ""
    if "unit" in rows and rows.unit.nunique() == 1:
        unit = str(rows.unit.iloc[0])
    title = item.measure or (col or fact["kind"]).replace("_", " ")
    title = title[:1].upper() + title[1:]
    title += f" · {unit}" if unit and unit not in title else ""
    numeric = list(rows.select_dtypes(include="number"))
    labels = quick.label_columns(rows, numeric)
    value = fact.get("value")
    if value is None or not math.isfinite(value):
        return fact
    if labels and fact["kind"] in ("rank", "versus") and col in rows:
        label = labels[0]
        rows = rows.dropna(subset=[col])
        if len(rows) < 2:
            return fact
        pair = fact["kind"] == "versus"
        if pair and len(rows) == 2 and {"indicator", "year"} <= set(rows.columns):
            first, second = rows.iloc[0], rows.iloc[1]
            fact["line"] = (
                f"{first[label]} and {second[label]} had equal {item.measure} in {first.year}."
                if first[col] == second[col]
                else f"{first[label]} had higher {item.measure} than {second[label]} in {first.year}."
            )

        gap = abs(rows[col].iloc[0] - rows[col].iloc[1])
        info = [
            ("Observations", len(rows)),
            ("Lowest", number(rows[col].min())),
            ("Highest", number(rows[col].max())),
            ("Median", number(rows[col].median())),
        ]
        if pair:
            info = [(str(r[label]), number(r[col])) for _, r in rows.iterrows()]
        chart = card(
            "pair" if pair else "bars",
            title,
            "Gap" if pair else str(rows[label].iloc[0]),
            number(gap if pair else value),
            info,
            bars=bars(rows.head(6), label, col),
            table=table(rows[[label, col]]),
        )
        if pair and len(rows) == 2 and rows[col].min() >= 0 and rows[label].is_unique:
            view = views.head_to_head(
                rows,
                [
                    {"name": label, "type": "category", "levels": 2},
                    {"name": col, "type": "number", "unit": unit, "levels": 2},
                ],
                col,
                label,
            )
            if view and view["rows"]:
                view["rows"][0]["label"] = item.measure or col
                for side in view["rows"][0]["sides"]:
                    side["display"] = number(side["mean"])
                chart["view"] = dict(
                    view,
                    dataset_id="quick-pair",
                    summary="",
                    shape="entities with attributes",
                )
        if "iso3" in rows and not pair:
            from .recommend import geography

            chart["geo"] = geography(rows, label, col)
        fact["chart"] = chart
    else:
        row = rows.iloc[-1]
        details = [
            (k.replace("_", " "), str(row[k]))
            for k in rows
            if k != col and pd.notna(row[k])
        ][:6]
        fact["chart"] = card(
            "figure",
            title,
            str(row[labels[0]])
            if labels and fact["kind"] == "lookup"
            else fact["kind"].capitalize(),
            number(value),
            details,
            table=table(rows),
        )
    return fact


def calculation(plan, evidence):
    if not evidence or not evidence["rows"]:
        return None
    cols, rows = evidence["columns"], evidence["rows"]
    if plan.crossover:
        steps = [
            {"name": f"{r[0]} {cols[0]}", "value": " vs ".join(r[1:])} for r in rows
        ]
        return card(
            "steps",
            " · ".join(cols[1:]),
            "First cheaper use",
            rows[-1][0],
            [
                (o.name, f"{o.fixed_fee} + {o.per_use} per use")
                for o in plan.crossover.options
            ],
            steps=steps,
            table=evidence,
        )
    if plan.prices:
        return card(
            "steps",
            "Cost per " + plan.prices.unit,
            "Lowest",
            number(min(float(r[-1]) for r in rows)),
            [(r[0], f"{r[1]} for {r[2]}") for r in rows],
            steps=[{"name": r[0], "value": number(float(r[-1]))} for r in rows],
            table=evidence,
        )
    # Only show the dependency chain of results actually used in the answer.
    targets = re.findall(r"\{(s\d+)\}", plan.answer)
    if not targets:
        return None
    needed = set(targets)
    for row in reversed(rows):
        if row[0] in needed:
            needed.update(re.findall(r"\bs\d+\b", row[2]))
    rows = [r for r in rows if r[0] in needed]
    primary = next(r for r in rows if r[0] == targets[-1])
    evidence = {"rows": rows, "columns": cols}
    steps = [{"name": r[1], "value": number(float(r[-1]))} for r in rows]
    return card(
        "steps",
        "Calculation",
        primary[1],
        number(float(primary[-1])),
        [(r[0], r[2]) for r in rows],
        steps=steps,
        table=evidence,
    )


def statistics(df, columns, labels, key, scope):
    data = df[[key, *columns]].copy()
    data[columns] = data[columns].apply(pd.to_numeric, errors="coerce")
    data = data.replace([np.inf, -np.inf], np.nan).dropna()
    n = len(data)
    if n < 3:
        raise ValueError("At least three complete observations are needed.")
    common = [("Complete rows", n), ("Excluded", len(df) - n)]
    x = data[columns[0]].to_numpy(dtype=float)
    if len(columns) == 2:
        y = data[columns[1]].to_numpy(dtype=float)
        if not np.ptp(x) or not np.ptp(y):
            raise ValueError("Both measures need to vary to compute correlation.")
        r = float(stats.pearsonr(x, y).statistic)
        rho = float(stats.spearmanr(x, y).statistic)
        fit = stats.linregress(x, y)
        if not math.isfinite(r) or not math.isfinite(rho):
            raise ValueError("Correlation is undefined for these measurements.")

        def axis(a):
            # Prefer round ticks but retain the complete observed extent.
            raw = float(np.ptp(a)) / 5
            base = 10 ** math.floor(math.log10(raw))
            step = min(
                (base * k for k in (1, 2, 2.5, 5, 10)), key=lambda k: abs(k - raw)
            )
            start, end = math.floor(a.min() / step), math.ceil(a.max() / step)
            return [
                {"v": i * step, "label": number(i * step)}
                for i in range(start, end + 1)
            ]

        chart = card(
            "scatter",
            scope,
            "Pearson r",
            f"{r:+.3f}",
            [("Rank correlation (Spearman)", f"{rho:+.3f}"), *common],
            x=labels[0],
            y=labels[1],
            xticks=axis(x),
            yticks=axis(y),
            fit=[
                [float(v), float(fit.intercept + fit.slope * v)]
                for v in (x.min(), x.max())
            ],
            points=[
                {"label": str(k), "x": float(a), "y": float(b)}
                for k, a, b in data.itertuples(index=False, name=None)
            ],
        )
        direction = (
            "little linear association"
            if abs(r) < 0.1
            else ("a positive association" if r > 0 else "a negative association")
        )
        first, second = [label.split(" (")[0] for label in labels]
        line = f"{first[:1].upper() + first[1:]} and {second} show {direction} across {n} paired observations (r = {r:+.3f})."
        notes = ["Correlation describes association, not cause."]
    else:
        quartiles = np.percentile(x, [25, 50, 75])
        counts, edges = np.histogram(
            x, bins=min(14, math.ceil(math.sqrt(n))) if np.ptp(x) else 1
        )
        mid = min(
            len(counts) - 1, int(np.searchsorted(edges, quartiles[1], side="right") - 1)
        )
        chart = card(
            "histogram",
            labels[0] + " · " + scope,
            "Median",
            number(quartiles[1]),
            [
                ("Lower quartile", number(quartiles[0])),
                ("Upper quartile", number(quartiles[2])),
                ("Minimum", number(x.min())),
                ("Maximum", number(x.max())),
                *common,
            ],
            bins=[
                {
                    "label": f"{number(edges[i])} – {number(edges[i + 1])}",
                    "count": int(c),
                    "height": float(100 * c / counts.max()),
                    "highlight": i == mid,
                }
                for i, c in enumerate(counts)
            ],
            low=number(edges[0]),
            high=number(edges[-1]),
        )
        line = f"Across {n} observations, median {labels[0]} was {number(quartiles[1])}. The middle half ranged from {number(quartiles[0])} to {number(quartiles[2])}."
        notes = ["The median splits the ordered observations in half."]
    data.columns = [key, *labels]
    chart["table"] = table(data)
    return {
        "status": "answered",
        "kind": chart["kind"],
        "line": line,
        "chart": chart,
        "caveats": notes,
    }


class Selection(Model):
    entry_id: str
    params: dict = Field(default_factory=dict)
    columns: list[str] = Field(max_length=2)


def analyse(question, item, client, http):
    count = 2 if item.comparison == "relationship" else 1
    choice = structured(
        client,
        Selection,
        "Select one matching catalogue and parameters. Copy exact identifiers without parentheses or units. Use exactly the requested number of distinct numeric column names, in question order. For world-bank use indicator codes as columns instead of value; supply the year in params. Use the requested place and ISO dates for daily data. Require identical scope. Do not substitute concepts. If unavailable set entry_id to empty and columns to [].",
        {
            "question": question,
            "count": count,
            "period": item.time.model_dump(mode="json"),
            "entries": cards(),
            "indicators": INDICATORS,
        },
        400,
    )
    entry = get_entry(choice.entry_id)
    columns = [c.split(" (")[0].strip() for c in choice.columns]
    if not entry or len(set(columns)) != count or len(columns) != count:
        raise ValueError("No matching measures in the catalogue.")
    params, _ = _clean_params(entry, choice.params, _today(), item)
    refs = []
    if entry.id == "world-bank":
        frame = None
        labels = []
        for code in columns:
            if code not in INDICATORS:
                raise ValueError("Unknown indicator.")
            data = fetch_entry(entry.id, dict(params, indicator=code), http)
            rows = pd.DataFrame(data.rows, columns=data.columns)
            part = rows[["country", "iso3", "year", "value"]].rename(
                columns={"value": code}
            )
            frame = (
                part
                if frame is None
                else frame.merge(
                    part.drop(columns="country"),
                    how="outer",
                    on=["iso3", "year"],
                    validate="one_to_one",
                )
            )
            label, unit = INDICATORS[code]
            labels.append(f"{label} ({unit})")
            refs.append({"name": "World Bank · " + label, "url": data.meta["url"]})
        if frame.year.nunique() != 1:
            raise ValueError("The measures do not cover the same year.")
        key = "country"
        scope = f"Reporting countries · {frame.year.iloc[0]}"
    else:
        approved = {c["name"] for c in entry.schema if c["kind"] == "quantity"}
        if not set(columns) <= approved:
            raise ValueError("The requested fields did not match the table schema.")
        data = fetch_entry(entry.id, params, http)
        frame = pd.DataFrame(data.rows, columns=data.columns)
        key = next((c for c in data.columns if c not in approved), None)
        if not key:
            raise ValueError("No row labels.")
        labels = [
            c.replace("_", " ")
            .replace("temperature 2m mean", "mean temperature")
            .replace("precipitation sum", "total precipitation")
            + (f" ({data.units[c]})" if data.units.get(c) else "")
            for c in columns
        ]
        scope = (
            " · ".join(
                str(params.get(c))
                for c in ("place", "start", "end", "season", "year")
                if params.get(c)
            )
            or entry.name
        )
        refs = [
            {
                "name": entry.name,
                "url": data.meta.get("url") or public(entry)["provenance"].get("url"),
            }
        ]
    result = statistics(frame, columns, labels, key, scope)
    if "iso3" in frame and count == 1:
        from .recommend import geography

        result["chart"]["geo"] = geography(
            frame.dropna(subset=columns), key, columns[0]
        )
    result.update(source=refs[0], references=refs[1:])
    return result
