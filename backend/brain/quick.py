"""Step 4, quick-fact depth: one plain line with the number and its source,
then 2–3 "go deeper" offers built from the data and the area.

Python computes every number. For catalogue rows the value is read and
compared in pandas. For a web table or a source passage the model only points
at a cell or a quote; the value shown is that literal text, checked to exist.
"""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
from brain.timing import timed
import math
import re
from typing import Literal

import pandas as pd
from pydantic import Field

from contract import Model
from discovery.playbook import load_all
from llm.client import ProviderError, structured

from .interpret import Interpretation

TIME = ("date", "year", "season", "month", "through", "updated", "modified", "first_release", "window")


def fmt(value) -> str:
    if value is None:
        return "n/a"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(v):
        return "n/a"
    if v.is_integer():
        return f"{int(v):,}"
    size = abs(v)
    digits = 1 if size >= 1000 else 2 if size >= 1 else 4
    return f"{v:,.{digits}f}".rstrip("0").rstrip(".")


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) > 1]


def same_thing(name: str, cell) -> bool:
    """A named thing matches a table label when every word of the shorter one
    starts a word of the other (a short first name matches the full one)."""
    a, b = _words(name), _words(cell)
    if not a or not b:
        return False
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return all(any(w == s or (len(s) >= 3 and w.startswith(s)) or (len(w) >= 4 and s.startswith(w))
                   for w in long) for s in short)


def exact(name: str, cell) -> bool:
    return _words(name) == _words(cell)


# A position column ("Rank", "No.", "#") orders rows; it is not a measure to relate.
RANK_NAME = re.compile(r"^\s*(rank(ing)?|no\.?|#|pos(ition)?)\s*(\d+)?\s*$", re.I)

# Intensive / ratio / rate quantities cannot be summed across rows.
_NON_ADDITIVE_TOKENS = {
    "pct", "percent", "percentage", "rate", "ratio", "avg", "average", "mean",
    "median", "index", "share", "proportion", "margin", "density", "speed",
    "velocity", "temp", "temperature", "celsius", "fahrenheit", "kelvin",
    "mph", "gpa", "bmi", "rating", "rank", "ranking",
}
_PER_UNIT = re.compile(r"\bper\s+[a-z0-9]+|(?<![\w/])[a-z°]+/[a-z0-9]+", re.I)
_RATE_OR_PCT = re.compile(r"%|\b(?:percent|percentage|pct|rate|ratio|share|proportion)\b", re.I)
_SUMMARY_WORD = re.compile(r"\b(?:average|mean|median|index)\b", re.I)
_RAW_COUNT_UNITS = {"count", "games", "matches", "events"}


def _is_non_additive(column: str, unit: str = "") -> bool:
    u = (unit or "").strip().lower()
    col_words = set(re.findall(r"[a-z0-9]+", (column or "").lower()))
    unit_words = set(re.findall(r"[a-z0-9]+", u))
    return (
        "%" in u
        or "°" in u
        or bool(_PER_UNIT.search(u))
        or "per" in col_words
        or bool(col_words & _NON_ADDITIVE_TOKENS)
        or bool(unit_words & _NON_ADDITIVE_TOKENS)
    )


def _basis_mismatch(item: Interpretation, column: str, unit: str = "") -> bool:
    """Reject a raw-count column when the reading asks for a per-unit rate, share or percentage."""
    asked = f"{item.measure or ''} {item.unit or ''}".lower()
    u = (unit or "").strip().lower()
    if u not in _RAW_COUNT_UNITS:
        return False
    asks_rate_or_pct = bool(_PER_UNIT.search(asked) or _RATE_OR_PCT.search(asked))
    return asks_rate_or_pct and not _is_non_additive(column, u)


def label_columns(df: pd.DataFrame, numeric: list[str]) -> list[str]:
    """Columns that name the rows: text with letters in most cells (not dashes or codes)."""
    out = []
    for c in df.columns:
        if c in numeric or c in TIME or pd.api.types.is_numeric_dtype(df[c]) or not df[c].notna().any():
            continue
        cells = df[c].dropna().astype(str)
        if cells.str.contains(r"[^\W\d_]", regex=True).mean() >= 0.6:
            out.append(c)
    # The column that names the rows (most distinct values) goes first.
    return sorted(out, key=lambda c: -df[c].nunique())


def time_column(df: pd.DataFrame) -> str | None:
    for name in TIME:
        if name in df.columns and df[name].nunique() > 1:
            return name
    return None


def _latest(rows: pd.DataFrame, tcol: str | None) -> pd.Series:
    return rows.sort_values(tcol).iloc[-1] if tcol else rows.iloc[0]


@timed("compute_table")
def frame_fact(df: pd.DataFrame, units: dict, item: Interpretation, column: str | None,
               answer_by: str = "value", group: str | None = None) -> dict | None:
    notes: list[str] = []
    fact = _frame_fact(df, units, item, column, answer_by, notes, group)
    if fact is not None and notes:
        fact["scope"] = " ".join(notes)
    if fact is not None:
        period = period_of(df)
        if period:
            fact["line"] = fact["line"].rstrip(".") + f" ({period})."
            fact["period"] = period
    return fact


def period_of(df: pd.DataFrame) -> str | None:
    """The season and cut-off date the rows cover, read from the rows, so the answer says it."""
    parts = []
    if "season" in df.columns and df["season"].nunique() == 1:
        parts.append(f"{df['season'].iloc[0]} season")
    if "through" in df.columns and df["through"].notna().any():
        parts.append(f"games through {df['through'].dropna().astype(str).max()[:10]}")
    return ", ".join(parts) or None


def count_fact(df: pd.DataFrame, item: Interpretation) -> dict | None:
    """'How many' answered by counting the rows that match the named things."""
    if item.comparison in ("over time", "share", "relationship"):
        return None
    asked = f"{item.measure or ''} {item.unit or ''}".lower()
    if _basis_mismatch(item, "count", "count") or _SUMMARY_WORD.search(asked):
        return None
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    labels = label_columns(df, numeric)
    rows = df
    for entity in item.entities:
        if entity.status == "nonexistent" or not entity.named:
            continue
        for col in labels:
            hit = rows[rows[col].astype(str).map(lambda v: same_thing(entity.name, v))]
            if not hit.empty:
                rows = hit
                break
    if rows.empty:
        return None
    key = next((c for c in labels if rows[c].nunique() == len(rows)), None)
    n = int(rows[key].nunique()) if key else len(rows)
    what = item.measure or "matching rows"
    return {"line": f"{what.capitalize()}: {n:,} in this source.", "value": n, "kind": "count",
            "rows": [r for _, r in rows.head(5).iterrows()], "column": None}


def total_fact(df: pd.DataFrame, units: dict, item: Interpretation, column: str | None, how: str) -> dict | None:
    """A total or an average over the rows in the window (daily rain over a month, say)."""
    if column not in df.columns or not pd.api.types.is_numeric_dtype(df[column]):
        return None
    unit = units.get(column) or ""   # only the unit the data states, never the one the question assumed
    if how == "sum" and _is_non_additive(column, unit):
        return None
    if _basis_mismatch(item, column, unit):
        return None
    tcol = time_column(df)
    rows = df[df[column].notna()]
    if item.comparison == "over time" and (not tcol or rows[tcol].nunique() < len(rows)):
        return None
    if tcol and (item.time.start or item.time.end):
        stamps = rows[tcol].astype(str).str[:10]
        if item.time.start:
            rows = rows[stamps >= item.time.start.isoformat()]
            stamps = rows[tcol].astype(str).str[:10]
        if item.time.end:
            rows = rows[stamps <= item.time.end.isoformat()]
    if rows.empty:
        return None
    value = float(rows[column].sum() if how == "sum" else rows[column].mean())
    span = f" from {rows[tcol].min()} to {rows[tcol].max()}" if tcol else ""
    measure = item.measure or column.replace("_", " ")
    what = "total" if how == "sum" else ("unweighted average" if not tcol and _is_non_additive(column, unit) else "average")
    line = (f"{measure.capitalize()}{span}: {fmt(value)}{' ' + unit if unit else ''} "
            f"({what} of {len(rows)} {'rows' if not tcol else tcol + ' values'}).")
    return {"line": line, "value": value, "kind": how, "rows": [r for _, r in rows.tail(5).iterrows()],
            "column": column}


def _frame_fact(df: pd.DataFrame, units: dict, item: Interpretation, column: str | None,
                answer_by: str = "value", notes: list | None = None, group: str | None = None) -> dict | None:
    """The quick value from a table already in hand. None when it cannot be read directly."""
    if answer_by == "count":
        return count_fact(df, item)
    if answer_by in ("sum", "mean") and group and group in df.columns and column in df.columns \
            and pd.api.types.is_numeric_dtype(df[column]) and df[group].nunique() > 1:
        unit = units.get(column) or ""
        if answer_by == "sum" and _is_non_additive(column, unit):
            return None
        if _basis_mismatch(item, column, unit):
            return None
        # Rows finer than the asked row: total (or average) per group, then read that table.
        keep = [c for c in df.columns if c != group and c != column and not pd.api.types.is_numeric_dtype(df[c])
                and df.groupby(group)[c].nunique().max() == 1]
        rolled = df.groupby(group, as_index=False).agg({column: answer_by, **{c: "first" for c in keep}})
        rolled = rolled[[group] + keep + [column]]
        if notes is not None:
            notes.append(f"{'Totals' if answer_by == 'sum' else 'Averages'} of {column.replace('_', ' ')} per {group}, "
                         f"from {len(df)} rows.")
        return _frame_fact(rolled, units, item, column, "value", notes)
    if answer_by in ("sum", "mean"):
        return total_fact(df, units, item, column, answer_by)
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c not in TIME]
    if column not in numeric:
        return None
    if _basis_mismatch(item, column, units.get(column) or ""):
        return None
    labels = label_columns(df, numeric)
    tcol = time_column(df)
    unit = units.get(column) or ""   # only the unit the data states, never the one the question assumed
    unit_text = f" {unit}" if unit and unit not in ("count", "indicator units") else ""
    if "unit" in df.columns and df["unit"].nunique() == 1 and not unit_text:
        unit_text = f" ({df['unit'].iloc[0]})"
    period_years = [str(d.year) for d in (item.time.start, item.time.end) if d]
    if tcol in ("year", "season") and period_years:
        within = df[df[tcol].astype(str).str[:4].isin(period_years)]
        if not within.empty:
            df = within
    named, scoped = [], []
    key0 = labels[0] if labels else None
    for entity in item.entities:
        if entity.status == "nonexistent" or not entity.named:
            continue
        for col in labels:
            cells = df[col].astype(str)
            hit = df[cells.map(lambda v: exact(entity.name, v))]
            if hit.empty:
                hit = df[cells.map(lambda v: same_thing(entity.name, v))]
            # A name that matches every row (a league, a currency pair) scopes the table; it is not
            # a row, unless the fetch was already narrowed to that one thing (a named player).
            narrowed = len(df) <= 3 and entity.kind not in ("organization", "event", "region", "currency")
            # When ranking, any name found outside the row-name column is a scope ("in <region>").
            wide = hit[key0].nunique() > 3 if key0 in hit else False
            if not hit.empty and key0 and col != key0 and len(hit) < len(df) \
                    and (wide or item.comparison == "rank"):
                # A name that covers many different rows (a region, a league) narrows the table.
                df = hit
                scoped.append(f"{col}: " + ", ".join(sorted(hit[col].astype(str).unique())[:3]))
                break
            if not hit.empty and ((len(hit) < len(df) and df[col].nunique() > 1) or narrowed):
                if col != key0 and not tcol and len(hit) > 1 and not narrowed:
                    # The name repeats across rows: rows here are not one per named thing,
                    # so this table cannot look it up or compare it.
                    return None
                named.append((entity.name, col, hit))
                break
    if item.comparison == "versus":
        required = _comparison_entities(item, item.restatement)
        if len(named) < 2 or (len(required) >= 2 and
                              {e.name for e in required} != {name for name, _, _ in named}):
            return None
    key = labels[0] if labels else None
    clean = df[df[column].notna()]
    if clean.empty:
        return None
    if scoped and notes is not None:
        notes.append("Only rows where " + "; ".join(scoped) + ".")

    def name_of(row):
        # The row's name, plus one short context label (a league, a continent) when there is one.
        if not labels:
            return ""
        parts = [str(row[c]) for c in labels[:2] if len(str(row[c])) <= 30 or c == labels[0]]
        # Ids ("Q20"), country codes beside the country's own name ("Ghana", "GHA") and empty cells are not names.
        parts = [p for i, p in enumerate(parts) if p not in ("", "nan", "None") and not re.fullmatch(r"Q\d+", p)
                 and not (i and re.fullmatch(r"[A-Z]{2,3}", p) and re.search(r"iso|code|alpha", str(labels[i]), re.I))]
        return " · ".join(parts[:2])

    def when(row):
        return f" ({row[tcol]})" if tcol and str(row.get(tcol, "")) not in ("", "nan") else ""

    measure = item.measure or column.replace("_", " ")
    if len(named) >= 2:
        values = []
        for name, col, rows in named:
            rows = rows[rows[column].notna()]
            if rows.empty:
                continue
            row = _latest(rows, tcol)
            values.append((name_of(row), float(row[column]), row))
        if len(values) >= 2:
            if item.comparison == "versus" and (len(values) != len(named) or
                    len({row.name for _, _, row in values}) != len(values)):
                return None
            values.sort(key=lambda v: -v[1])
            (a, va, ra), (b, vb, _) = values[0], values[1]
            gap = va - vb
            pairs = [f"{fmt(v)} for {n}" for n, v, _ in values]
            line = f"{measure[:1].upper() + measure[1:]}{when(ra)}: " + ", ".join(pairs[:-1]) + f" and {pairs[-1]}{unit_text}."
            line += f" {a} is higher by {fmt(gap)}" + (f" ({fmt(100 * gap / abs(vb))}%)." if vb else ".")
            return {"line": line, "value": va, "kind": "versus",
                    "rows": [v[2] for v in values], "column": column}
    if len(named) == 1 and item.comparison not in ("rank", "versus"):
        rows = named[0][2]
        rows = rows[rows[column].notna()]
        if rows.empty:
            return None
        row = _latest(rows, tcol)
        line = f"{name_of(row)}{when(row)}: {measure} {fmt(row[column])}{unit_text}."
        if tcol and len(rows) > 1 and item.comparison == "over time":
            first = rows.sort_values(tcol).iloc[0]
            change = float(row[column]) - float(first[column])
            line += f" Change since {first[tcol]}: {'+' if change >= 0 else ''}{fmt(change)}{unit_text}."
        return {"line": line, "value": float(row[column]), "kind": "lookup", "rows": [row], "column": column}
    if key and (item.comparison in ("rank", "list") or item.direction
                or (not named and item.comparison not in ("over time", "relationship", "share"))):
        if tcol and tcol not in ("year", "season") and clean[tcol].nunique() > 1 and not labels:
            return None
        if tcol and labels and clean[tcol].nunique() > 1:
            clean = clean[clean[tcol] == clean[tcol].max()]
        low = item.direction == "lowest"
        ordered = clean.sort_values(column, ascending=low)
        top = ordered.iloc[0]
        rest = ", ".join(f"{name_of(r)} {fmt(r[column])}" for _, r in ordered.iloc[1:3].iterrows())
        line = (f"{'Lowest' if low else 'Highest'} {measure}{when(top)}: {name_of(top)} with "
                f"{fmt(top[column])}{unit_text}." + (f" Next: {rest}." if rest else ""))
        return {"line": line, "value": float(top[column]), "kind": "rank",
                "rows": [r for _, r in ordered.iloc[:3].iterrows()], "column": column}
    if not labels and tcol:
        ordered = clean.sort_values(tcol)
        last, first = ordered.iloc[-1], ordered.iloc[0]
        line = f"{measure.capitalize()} on {last[tcol]}: {fmt(last[column])}{unit_text}."
        if len(ordered) > 1:
            change = float(last[column]) - float(first[column])
            line += f" Since {first[tcol]}: {'+' if change >= 0 else ''}{fmt(change)}{unit_text}."
        return {"line": line, "value": float(last[column]), "kind": "series", "rows": [last], "column": column}
    return None


def offers(item: Interpretation, df: pd.DataFrame | None, column: str | None, fact: dict | None,
           *, has_time: bool = False) -> list[dict]:
    """2–3 deeper questions built from what the data holds and the area's measures."""
    measure = item.measure or (column or "this").replace("_", " ")
    names = [e.name for e in item.entities if e.status == "real" and e.named][:2]
    subject = " and ".join(names) if names else None
    out = []
    numeric = []
    if df is not None:
        numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c not in TIME
                   and not RANK_NAME.match(str(c))]
    if has_time or (df is not None and time_column(df)):
        out.append({"kind": "trend", "label": "Trend over time",
                    "question": f"How has {measure}{' for ' + subject if subject else ''} changed over time?"})
    if df is not None and fact:
        labels = label_columns(df, numeric)
        if labels:
            shown = {str(r[labels[0]]) for r in fact.get("rows", [])}
            others = (df[df[column].notna()].sort_values(column, ascending=item.direction == "lowest")[labels[0]]
                      .astype(str).drop_duplicates())
            peers = [o for o in others if o not in shown][:3]
            if peers:
                matched_subject = subject if any(same_thing(n, s) for n in names for s in shown) else None
                who = matched_subject or ", ".join(sorted(shown)[:2]) or "the leader"
                out.append({"kind": "compare", "label": "Compare",
                            "question": f"How does {who} compare with {', '.join(peers)} on {measure}?"})
    after = numeric[numeric.index(column) + 1:] + numeric[:numeric.index(column)] if column in numeric else numeric
    other = [c for c in after if c != column and df[c].notna().any()]
    if other:
        pick = other[0].replace("_", " ")
        out.append({"kind": "relate", "label": "Relate",
                    "question": f"Does {measure} go together with {pick}?"})
    else:
        doc = load_all().get(item.category) or {}
        own = set(re.findall(r"[a-z]+", measure.lower()))
        for m in doc.get("measures", []):
            if not own & set(re.findall(r"[a-z]+", m["name"].lower())):
                out.append({"kind": "relate", "label": "Relate to another dataset",
                            "question": f"Does {measure} relate to {m['name']}"
                                        + (f" for {subject}?" if subject else "?")})
                break
    if len(out) < 2:
        out.append({"kind": "spread", "label": "How it varies",
                    "question": f"How much does {measure} vary{' for ' + subject if subject else ''}, and what drives it?"})
    return out[:3]


# ---------------------------------------------------------------------------
# Web tables and passages: the model points, Python reads
# ---------------------------------------------------------------------------


NUMERIC = re.compile(r"^[\s$€£¥#~]*[-+−]?\d[\d,.\s]*%?$")


class Point(Model):
    found: Literal["table", "passage", "none"]
    candidate: int | str | None = None
    row: int | str | None = None
    column: str | None = None
    passage: int | str | None = None
    quote: str | None = Field(None, max_length=800)
    sentence: str = Field("", max_length=400)


POINT = (
    "Find where the sources answer the reading. Do not answer from memory. Only a table or passage that "
    "measures the asked measure for the asked things counts: a related but different measure (a "
    "different scope, a per-region leader, a proxy) is found='none'. If a table cell answers it, "
    "give found='table', the candidate index, the row index (as numbered) and the exact header of the "
    "column holding the asked value (the number for how many/much questions, the name for who/which). "
    "Otherwise, if a passage states it, give found='passage', the passage index and quote = the exact "
    "shortest span of that passage that states the answer (copied character for character). If neither "
    "answers it, found='none'. sentence: one plain sentence answering the question with the literal "
    "placeholder {value} where the answer goes and, for a table row, {row} where the row's name goes; "
    "put no names or numbers in it that are not in the question."
)


def _int(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def passages(documents: list[dict], item: Interpretation, limit: int = 24) -> list[dict]:
    want = set(_words(" ".join([item.measure or ""] + [e.name for e in item.entities])))
    out = []
    for d in documents:
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", unescape_numbers(d.get("text", ""))):
            sentence = sentence.strip()
            if not 30 <= len(sentence) <= 500:
                continue
            score = len(want & set(_words(sentence))) + (0.5 if re.search(r"\d", sentence) else 0)
            if score:
                out.append({"score": score, "text": sentence, "url": d["url"], "title": d["title"]})
    out.sort(key=lambda p: -p["score"])
    return out[:limit]


def _sentence(template: str, value: str, item: Interpretation, question: str, row: str = "") -> str:
    """The model's sentence with the literal value (and row name) put in by Python. Any number
    the model wrote itself, outside the question, voids the sentence."""
    allowed = set(re.findall(r"\d+", question + " " + item.restatement))
    rest = template.replace("{value}", "").replace("{row}", "")
    if "{value}" not in template or any(n not in allowed for n in re.findall(r"\d+", rest)) or "{" in rest \
            or ("{row}" in template and not row):
        return f"{item.restatement.rstrip('.')}: {value}" + (f" ({row})" if row else "") + "."
    return template.replace("{value}", value).replace("{row}", row).replace("..", ".")


def _comparison_entities(item: Interpretation, question: str):
    named = [e for e in item.entities if e.named and e.status != "nonexistent"]
    # An explicitly named location after "in" can scope two non-location subjects.
    if sum(e.kind not in ("country", "region", "city") for e in named) >= 2:
        named = [e for e in named if not (
            e.kind in ("country", "region", "city")
            and re.search(r"\bin\s+" + re.escape(e.name) + r"\b", question, re.I)
        )]
    # Ignore an inferred parent only if all mentions are inside a more specific name.
    # A parent named separately remains a comparison subject.
    words = [_words(e.name) for e in named]
    question_words = _words(question)
    spans = [[(i, i + len(w)) for i in range(len(question_words) - len(w) + 1)
              if w and question_words[i:i + len(w)] == w] for w in words]
    return [e for j, e in enumerate(named) if not (
        spans[j] and any(len(words[j]) < len(words[k]) and spans[k]
            and all(any(a <= x and y <= b for a, b in spans[k]) for x, y in spans[j])
            for k in range(len(named)) if k != j))]

def _table_comparison(item: Interpretation, question: str, cand: dict, column: str) -> dict | None:
    """Read all named subjects from distinct, unambiguous rows, never one cell for both."""
    entities = _comparison_entities(item, question)
    rows = cand["rows"]
    header = rows[0]
    if len(entities) < 2 or any(not _words(e.name) for e in entities) or header.count(column) != 1:
        return None
    value_col = header.index(column)
    for label_col in range(len(header)):
        if label_col == value_col:
            continue
        found = []
        for entity in entities:
            hits = [(i, row) for i, row in enumerate(rows[1:41], 1)
                    if len(row) > max(label_col, value_col) and exact(entity.name, row[label_col])]
            if len(hits) != 1 or hits[0][0] in [i for i, _ in found]:
                break
            found.append(hits[0])
        if len(found) != len(entities):
            continue
        pairs = [(str(row[label_col]).strip(), str(row[value_col]).strip()) for _, row in found]
        if any(not label or not value or value.lower() in ("n/a", "na", "null", "none", "-")
               for label, value in pairs):
            return None
        line = column + ": " + "; ".join(f"{label} — {value}" for label, value in pairs) + "."
        return {"line": line, "value": "; ".join(value for _, value in pairs),
                "evidence": line, "source": {"title": cand["title"], "url": cand["url"]},
                "kind": "table"}
    return None


def web_fact(client, item: Interpretation, question: str, candidates: list[dict], documents: list[dict]) -> dict | None:
    tables = [{"candidate": i, "title": c["title"], "header": c["rows"][0],
               "rows": {str(n): r for n, r in enumerate(c["rows"][1:41], 1)}}
              for i, c in enumerate(candidates[:3])]
    texts = passages(documents, item)
    payload = {"reading": item.restatement, "question": question, "tables": tables,
               "passages": [{"passage": i, "text": p["text"]} for i, p in enumerate(texts)]}
    if not tables and not texts:
        return None
    try:
        point = structured(client, Point, POINT, payload, 900)
    except ProviderError:
        return None
    index, row_n, passage_n = _int(point.candidate), _int(point.row), _int(point.passage)
    if point.found == "table" and index is not None and 0 <= index < len(tables):
        cand = candidates[index]
        header = cand["rows"][0]
        if point.column in header and row_n is not None and 1 <= row_n < min(len(cand["rows"]), 41):
            if item.comparison == "versus":
                fact = _table_comparison(item, question, cand, point.column)
                if fact:
                    fact["candidate"] = index
                return fact
            row = cand["rows"][row_n]
            value = row[header.index(point.column)].strip()
            if value:
                names = [c for i, c in enumerate(row) if c and c != value and not NUMERIC.match(c)]
                label = names[0] if names else ""
                return {"line": _sentence(point.sentence, value, item, question, label), "value": value,
                        "evidence": f"{point.column}: {value}" + (f" (row: {label})" if label else ""),
                        "source": {"title": cand["title"], "url": cand["url"]}, "kind": "table",
                        "candidate": index}
    if point.found == "passage" and passage_n is not None and 0 <= passage_n < len(texts):
        text = texts[passage_n]
        quote = (point.quote or "").strip()
        if quote and quote in text["text"] and re.search(r"\w", quote):
            if item.comparison == "versus":
                entities = _comparison_entities(item, question)
                words = " " + " ".join(_words(quote)) + " "
                if len(entities) < 2 or any(not _words(e.name) or " " + " ".join(_words(e.name)) + " " not in words for e in entities):
                    return None
                return {"line": quote, "value": quote, "evidence": quote,
                        "source": {"title": text["title"], "url": text["url"]}, "kind": "passage"}
            # A long quote is the source's own sentence: show it as written, not inside ours.
            line = (quote[0].upper() + quote[1:]).rstrip(".") + "." if len(quote.split()) > 7 \
                else _sentence(point.sentence, quote, item, question)
            return {"line": line, "value": quote,
                    "evidence": "“" + text["text"][:300] + "”",
                    "source": {"title": text["title"], "url": text["url"]}, "kind": "passage"}
    return None
