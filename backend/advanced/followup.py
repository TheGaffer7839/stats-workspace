"""Follow-ups: a short text after an answer becomes ONE structured change on
the same data — keep or drop rows, measure a different column, or split by a
different group — and Python checks it against the real columns and values
before /answer runs again.

Deterministic rules read the common shapes first ("only weekdays", "only
Asia", "without Saturday", "by month"). Only when no rule fits does the model
pick a change, and it may only name columns and values that exist; anything
else is reported as what's missing, never guessed.
"""
from __future__ import annotations

import re
import math
from typing import Literal

import pandas as pd
from pydantic import Field

from contract import Model
from llm.client import ProviderError, structured
from . import DAYS, GROUPABLE, MAX_LEVELS, MEASURES, describe_columns, human
from .calendar import calendar_columns

WEEKDAYS = DAYS[:5]
WEEKEND = DAYS[5:]
MAX_VALUES = 40


class Change(Model):
    kind: Literal["filter", "measure", "group", "missing"]
    column: str | None = Field(None, max_length=80)
    keep: list[str] | None = Field(None, max_length=MAX_VALUES)
    drop: list[str] | None = Field(None, max_length=MAX_VALUES)
    op: Literal["<", "<=", ">", ">="] | None = None
    value: float | None = None
    needs: str | None = Field(None, max_length=120)
    why: str = Field("", max_length=200)


class Selection(Model):
    """Explicit column choices from the last successful follow-up, not numbers."""
    value_column: str | None = Field(None, max_length=80)
    group_column: str | None = Field(None, max_length=80)


class FollowUpRequest(Model):
    question: str = Field(min_length=1, max_length=400)
    followup: str = Field(min_length=1, max_length=200)
    change: Change | None = None
    selection: Selection | None = None


class Missing(Exception):
    """The follow-up needs something this table does not have."""


def _plain(text: str) -> str:
    return re.sub(r"[_\s]+", " ", str(text).strip().lower())


def _labels(series: pd.Series) -> list[str]:
    return [str(v) for v in series.dropna().astype(str).unique()]


def _mentions(text: str, label: str) -> bool:
    phrase = _plain(label)
    if len(phrase) < 2:
        return False
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?:s|es)?(?!\w)", text) is not None


def context(data: pd.DataFrame, cols: list[dict]) -> list[dict]:
    """What the model may see: every column with its type and real values."""
    out = []
    for c in cols:
        item = {"name": c["name"], "type": c["type"], "unit": c["unit"]}
        if c["type"] in MEASURES or c["type"] == "rank":
            x = pd.to_numeric(data[c["name"]], errors="coerce").dropna()
            if len(x):
                item.update(min=float(x.min()), max=float(x.max()))
        else:
            labels = _labels(data[c["name"]])
            item["values"] = labels[:MAX_VALUES]
            if len(labels) > MAX_VALUES:
                item["more_values"] = len(labels) - MAX_VALUES
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Deterministic rules
# ---------------------------------------------------------------------------

ONLY = r"(?:only|just|keep|for|on|in|limit(?:ed)? to|restrict(?:ed)? to)"
DROP = r"(?:without|except|excluding|exclude|not|no|drop|remove|minus|ignore|ignoring|skip)"


def rules(text: str, data: pd.DataFrame, cols: list[dict]) -> Change | None:
    t = " " + _plain(text) + " "
    negate = re.search(r"\b" + DROP + r"\b", t) is not None
    # Weekdays / weekends on a day-name column or a derived weekend column.
    part = "weekdays" if re.search(r"\bweek ?days?\b", t) else "weekends" if re.search(r"\bweek ?ends?\b", t) else None
    if part:
        for c in cols:
            if c["weekday"]:
                labels = _labels(data[c["name"]])
                wanted = WEEKDAYS if part == "weekdays" else WEEKEND
                keep = [lab for lab in labels if lab.strip().lower()[:3] in {d[:3] for d in wanted}]
                if negate:
                    keep = [lab for lab in labels if lab not in keep]
                return Change(kind="filter", column=c["name"], keep=keep, why=f"{'not ' if negate else 'only '}{part}")
        for c in cols:
            if set(_labels(data[c["name"]])) == {"Weekday", "Weekend"} or set(_labels(data[c["name"]])) <= {"Weekday", "Weekend"} and c["name"].endswith("weekend"):
                label = "Weekday" if part == "weekdays" else "Weekend"
                keep = [label] if not negate else [x for x in ("Weekday", "Weekend") if x != label]
                return Change(kind="filter", column=c["name"], keep=keep, why=f"{'not ' if negate else 'only '}{part}")
        raise Missing(f"This table has no date or day of the week for each row, so it cannot be split into {part}. "
                      "Add a date or weekday column.")
    # A level of a category named in the text: keep it, or drop it.
    hits: list[tuple[str, str]] = []
    for c in cols:
        if c["type"] not in GROUPABLE | {"text"}:
            continue
        for label in _labels(data[c["name"]])[:400]:
            if _mentions(t, label):
                hits.append((c["name"], label))
    if hits:
        column = max({h[0] for h in hits}, key=lambda name: sum(h[0] == name for h in hits))
        values = [label for name, label in hits if name == column]
        if negate:
            return Change(kind="filter", column=column, drop=values, why="without " + ", ".join(values))
        if re.search(r"\b" + ONLY + r"\b", t) or len(t.split()) <= 4:
            return Change(kind="filter", column=column, keep=values, why="only " + ", ".join(values))
    # "by month", "per region", "split by team": a different group.
    by = re.search(r"\b(?:by|per|across|split by|grouped by|between)\s+([a-z0-9 ]{2,40}?)\s*(?:instead)?\s*[?.!]?\s*$", t)
    if by:
        target = _plain(by.group(1))
        for c in cols:
            if _plain(c["name"]) == target or _plain(human(c["name"], c["unit"])) == target or _plain(c["name"]).rstrip("s") == target.rstrip("s"):
                return Change(kind="group", column=c["name"], why="by " + human(c["name"]))
    # A measure named outright ("what about rebounds?").
    for c in cols:
        if c["type"] in MEASURES and (_mentions(t, c["name"]) or _mentions(t, human(c["name"], c["unit"]))):
            return Change(kind="measure", column=c["name"], why=human(c["name"], c["unit"]) + " instead")
    return None


# ---------------------------------------------------------------------------
# Model fallback, then validation against the real table
# ---------------------------------------------------------------------------

INSTRUCTION = (
    "A user got an answer from a table and typed a short follow-up. Turn the follow-up into exactly "
    "one change on the SAME table. kind 'filter': keep or drop rows; set column and keep (or drop) "
    "using only values copied exactly from that column's values list, or for a numeric column set op "
    "and value. kind 'measure': answer about a different numeric column. kind 'group': compare across a "
    "different category column. kind 'missing': the table has no column or values for what the user "
    "means (for example a skill, region or property that is not a column); set needs to a short noun "
    "phrase naming the missing data. Never invent a column or a value. Use 'missing' when unsure. "
    "why: at most 12 words."
)


def ask_model(client, question: str, text: str, data: pd.DataFrame, cols: list[dict]) -> Change:
    if client is None:
        raise ProviderError("no model")
    payload = {"question": question, "followup": text, "columns": context(data, cols)}
    return structured(client, Change, INSTRUCTION, payload, 300)


def _match(values: list[str], labels: list[str], column: str) -> list[str]:
    lookup = {_plain(lab): lab for lab in labels}
    out, unknown = [], []
    for v in values:
        key = _plain(v)
        hit = lookup.get(key) or lookup.get(key.rstrip("s")) or next(
            (lab for k, lab in lookup.items() if k.rstrip("s") == key.rstrip("s")), None)
        (out if hit else unknown).append(hit or v)
    if unknown:
        shown = ", ".join(labels[:12]) + (f" and {len(labels) - 12} more" if len(labels) > 12 else "")
        raise Missing(f"There are no rows where {human(column)} is " + " or ".join(unknown) +
                      f". The {human(column)} values here are: {shown}.")
    return list(dict.fromkeys(out))


def validate(change: Change, data: pd.DataFrame, cols: list[dict], text: str) -> Change:
    by = {c["name"]: c for c in cols}
    names = ", ".join(human(c["name"], c["unit"]) for c in cols if not c.get("derived"))
    if change.kind == "missing":
        need = (change.needs or "that").strip().rstrip(".")
        raise Missing(f"This table can't answer “{text.strip()}”: it has no {need}. "
                      f"Add a column for it, one value per row. Columns here: {names}.")
    if change.column not in by:
        raise Missing(f"This table has no column called “{change.column}”. Columns here: {names}.")
    col = by[change.column]
    if change.kind == "measure":
        if col["type"] not in MEASURES:
            raise Missing(f"{human(change.column).capitalize()} is not a measured number, so it cannot be averaged or compared.")
        return change
    if change.kind == "group":
        if col["type"] not in GROUPABLE or not 2 <= col["levels"] <= MAX_LEVELS:
            raise Missing(f"{human(change.column).capitalize()} cannot split the rows into 2 to {MAX_LEVELS} groups.")
        return change
    # filter
    if change.op is not None:
        if change.value is None or col["type"] not in MEASURES | {"rank"}:
            raise Missing(f"{human(change.column).capitalize()} is not numeric, so it cannot be cut at a value.")
        return change.model_copy(update={"keep": None, "drop": None})
    labels = _labels(data[change.column])
    if change.keep:
        return change.model_copy(update={"keep": _match(change.keep, labels, change.column), "drop": None})
    if change.drop:
        return change.model_copy(update={"drop": _match(change.drop, labels, change.column), "keep": None})
    raise Missing("Say which rows to keep, for example “only weekends” or “without Saturday”.")


def mask(change: Change, data: pd.DataFrame) -> pd.Series:
    series = data[change.column]
    if change.op is not None:
        x = pd.to_numeric(series, errors="coerce")
        return {"<": x < change.value, "<=": x <= change.value,
                ">": x > change.value, ">=": x >= change.value}[change.op].fillna(False)
    text = series.astype(str)
    if change.keep:
        return series.notna() & text.isin(change.keep)
    return ~(series.notna() & text.isin(change.drop or []))


def describe(change: Change, kept: int, total: int) -> str:
    name = human(change.column)
    if change.kind == "measure":
        return f"Measuring {name} instead"
    if change.kind == "group":
        return f"Comparing by {name}"
    if change.op is not None:
        what = f"{name} {change.op} {change.value:g}"
    elif change.keep:
        what = f"{name}: " + ", ".join(change.keep)
    else:
        what = f"{name}: all except " + ", ".join(change.drop or [])
    return f"Only rows where {what} ({kept} of {total} rows)"


def strip_excluded(question: str, change: Change, data: pd.DataFrame, keep: pd.Series) -> tuple[str, list[str]]:
    """Drop words in the original question that name rows the follow-up removed."""
    gone = sorted(set(_labels(data.loc[~keep, change.column])) - set(_labels(data.loc[keep, change.column])))
    out, removed = question, []
    for label in gone:
        pattern = r"(?<!\w)" + re.escape(str(label)) + r"s?(?!\w)"
        if re.search(pattern, out, re.I):
            out = re.sub(pattern, "", out, flags=re.I)
            removed.append(label)
    return re.sub(r"\s{2,}", " ", out).strip(), removed


def adjust_options(df: pd.DataFrame, units: dict) -> list[dict]:
    data, _ = calendar_columns(df)
    cols = describe_columns(data, units or {}, {})
    items = context(data, cols)
    return [{**item, "can_measure": col["type"] in MEASURES,
             "can_group": col["type"] in GROUPABLE and 2 <= col["levels"] <= MAX_LEVELS}
            for item, col in zip(items, cols)]


def plan(client, df: pd.DataFrame, units: dict, question: str, text: str,
         direct: Change | None = None, selection: Selection | None = None) -> dict:
    """The validated change and the rows it leaves. Raises Missing."""
    data, derived = calendar_columns(df)
    cols = describe_columns(data, units or {}, {})
    for c in cols:
        c["derived"] = c["name"] in derived
    change = direct if direct is not None else rules(text, data, cols)
    source = "control" if direct is not None else "rules"
    if change is None:
        try:
            change = ask_model(client, question, text, data, cols)
            source = "model"
        except ProviderError:
            raise Missing("This follow-up needs the language model to read it, and it is not available. "
                          "Try a direct wording such as “only weekends”, “without Saturday” or “by month”.") from None
    if direct is not None:
        if direct.kind == "missing":
            raise Missing("Choose a filter, measurement or group from the available data.")
        if direct.op and (direct.value is None or not math.isfinite(direct.value)):
            raise Missing("Enter a finite numeric cutoff.")
        if direct.kind == "filter" and direct.op is None:
            if direct.column not in data or not set(direct.keep or direct.drop or []).issubset(_labels(data[direct.column])):
                raise Missing("The selected values are no longer in this column.")
            # The control sends exact labels. Do not apply the text path's fuzzy label matching.
            if direct.keep or direct.drop:
                change = direct.model_copy(update={"drop": None} if direct.keep else {"keep": None})
            else:
                raise Missing("Choose a value to filter.")
        else:
            change = validate(change, data, cols, text)
    else:
        change = validate(change, data, cols, text)
    out = {"change": change, "source": source, "rows": df, "question": question, "caveats": [],
           "value": selection.value_column if selection else None,
           "group": selection.group_column if selection else None}
    if change.kind == "measure":
        out["value"] = change.column
    elif change.kind == "group":
        out["group"] = change.column
    else:
        keep = mask(change, data)
        kept = int(keep.sum())
        if kept == 0:
            raise Missing("No rows are left after that follow-up.")
        if kept == len(df):
            raise Missing(f"Every row already matches “{text.strip()}”, so nothing would change.")
        out["rows"] = df.loc[keep.values].reset_index(drop=True)
        out["question"], removed = strip_excluded(question, change, data, keep)
        if removed:
            out["caveats"].append(", ".join(r.capitalize() for r in removed) + " " + ("is" if len(removed) == 1 else "are") +
                                  " outside your follow-up, so this answer uses only the remaining rows.")
    # Revalidate inherited choices on the rows that remain. In particular,
    # a filter may collapse a previously valid grouping into one level.
    if out["value"] or out["group"]:
        available = {c["name"]: c for c in adjust_options(out["rows"], units)}
        for role, flag in (("value", "can_measure"), ("group", "can_group")):
            column = out[role]
            if column and not available.get(column, {}).get(flag):
                raise Missing(f"Your selected {role} column “{column}” is no longer usable on these rows. "
                              "Choose a different adjustment or undo the filter.")
    out["label"] = describe(change, len(out["rows"]), len(df))
    return out
