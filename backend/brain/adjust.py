"""Adjust an answer ("tweak it"): change the data behind a Start answer and let Python
recompute the same kind of sentence.

Every adjustment is one step on the ORIGINAL rows; the client keeps the list, so undo is
dropping the last step and nothing is ever lost. The controls offered come from the real
columns of the data behind that answer, read with the partner's Adjust logic
(advanced.followup: adjust_options / validate / mask), so a control that does not apply
to the data is never shown and a value that is not in the data is never accepted.

Calculations from the user's own numbers ("compute" answers) keep their plan, so the
person can change an input number and the same Python calculator runs again.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections import OrderedDict
from decimal import Decimal, DecimalException, InvalidOperation
from threading import Lock
from typing import Literal
from uuid import uuid4

import pandas as pd
from fastapi import HTTPException
from pydantic import Field, ValidationError

from advanced import followup, human
from advanced.calendar import calendar_columns
from advanced import describe_columns
from contract import Model
from evidence.discovery import csv_bytes
from llm.client import ProviderError
from sources import SourceFetchError, fetch_entry, get_entry, to_csv_bytes

from . import quick
from .decision import NUMBER, SMALL, Decision, calculate, numeric_text
from .interpret import Entity, Interpretation

MAX_STEPS = 12
MAX_COMPARE = 6
MAX_VALUES = 60


class _TTL:
    def __init__(self, size=256, seconds=3600):
        self.size, self.seconds, self.items, self.lock = size, seconds, OrderedDict(), Lock()

    def put(self, value) -> str:
        key = uuid4().hex
        with self.lock:
            self.items[key] = (time.monotonic(), value)
            while len(self.items) > self.size:
                self.items.popitem(last=False)
        return key

    def get(self, key):
        with self.lock:
            item = self.items.get(key)
            if item is None or time.monotonic() - item[0] > self.seconds:
                return None
            return item[1]


ANSWERS = _TTL()
CALCS = _TTL()
ROWS = _TTL()   # verified rows behind answers read from pages, in memory only


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class Step(Model):
    """One adjustment. Only the fields of its kind are used."""
    kind: Literal["window", "filter", "cutoff", "measure", "group", "compare", "direction"]
    column: str | None = Field(None, max_length=120)
    start: str | None = Field(None, max_length=20)
    end: str | None = Field(None, max_length=20)
    keep: list[str] | None = Field(None, max_length=MAX_VALUES)
    drop: list[str] | None = Field(None, max_length=MAX_VALUES)
    op: Literal["<", "<=", ">", ">="] | None = None
    value: float | None = None
    values: list[str] | None = Field(None, max_length=MAX_COMPARE)
    how: Literal["sum", "mean"] | None = None
    direction: Literal["highest", "lowest"] | None = None


class OpenAsk(Model):
    question: str = Field(min_length=1, max_length=400)
    reading: dict
    line: str = Field("", max_length=2000)
    next: dict


class AdjustAsk(Model):
    adjust_id: str = Field(min_length=32, max_length=32)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)


class TextAsk(Model):
    adjust_id: str = Field(min_length=32, max_length=32)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    text: str = Field(min_length=2, max_length=200)


class CalcAsk(Model):
    calc_id: str = Field(min_length=32, max_length=32)
    inputs: dict[str, str] = Field(default_factory=dict, max_length=24)


class Unusable(Exception):
    """The adjustment does not fit this data; the message says why, in plain words."""


# ---------------------------------------------------------------------------
# What the data behind an answer can do
# ---------------------------------------------------------------------------

def numeric_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])
            and not quick.RANK_NAME.match(str(c)) and c not in quick.TIME]


def time_axis(df: pd.DataFrame) -> dict | None:
    """The column that orders rows in time, if one varies: a date or a year/season number."""
    for name in df.columns:
        series = df[name]
        if pd.api.types.is_numeric_dtype(series):
            if str(name).lower() in ("year", "season") and series.nunique() > 1:
                years = sorted(int(v) for v in series.dropna().unique())
                return {"column": name, "kind": "year", "min": str(years[0]), "max": str(years[-1]),
                        "values": [str(y) for y in years][:200]}
            continue
        text = series.dropna().astype(str).str.strip()
        if len(text) and text.str.match(r"^\d{4}-\d\d-\d\d").all() and text.str[:10].nunique() > 1:
            return {"column": name, "kind": "date", "min": text.str[:10].min(), "max": text.str[:10].max()}
    return None


def key_column(df: pd.DataFrame) -> str | None:
    labels = quick.label_columns(df, numeric_columns(df))
    return labels[0] if labels else None


def controls(df: pd.DataFrame, units: dict, column: str | None, fact: dict | None, axis: dict | None) -> list[dict]:
    """Only the controls that make sense for these rows and this answer."""
    options = {o["name"]: o for o in followup.adjust_options(df, units)}
    key = key_column(df)
    tname = axis["column"] if axis else None
    out: list[dict] = []
    if axis:
        out.append({"kind": "window", "axis": axis["kind"],
                    **{k: v for k, v in axis.items() if k != "kind"}})
    filters = [{"column": n, "label": human(n), "values": o["values"]}
               for n, o in options.items()
               if "values" in o and n not in (key, tname) and n in df.columns
               and 2 <= len(o["values"]) <= 40 and not o.get("more_values")]
    if filters:
        out.append({"kind": "filter", "columns": filters})
    numbers = [{"column": n, "label": human(n, units.get(n)), "min": o["min"], "max": o["max"]}
               for n, o in options.items()
               if o.get("can_measure") and n in numeric_columns(df) and o.get("min") is not None
               and o["min"] < o["max"]]
    if numbers:
        out.append({"kind": "cutoff", "columns": numbers})
    measures = [m for m in numbers if m["column"] != column]
    if measures and column:
        out.append({"kind": "measure", "current": column, "current_label": human(column, units.get(column)),
                    "columns": measures})
    groups = [{"column": n, "label": human(n)} for n, o in options.items()
              if o.get("can_group") and n in df.columns and n != tname
              and df[n].nunique() < len(df)]           # grouping only means something when groups repeat
    if groups and column:
        out.append({"kind": "group", "columns": groups})
    kind = (fact or {}).get("kind")
    if key and kind in ("rank", "lookup", "versus") and df[key].nunique() >= 2:
        values = sorted(df[key].dropna().astype(str).unique().tolist())
        out.append({"kind": "compare", "column": key, "label": human(key), "values": values[:400]})
    if kind == "rank":
        out.append({"kind": "direction"})
    return out


# ---------------------------------------------------------------------------
# Applying steps
# ---------------------------------------------------------------------------

def _filter(df: pd.DataFrame, units: dict, step: Step) -> tuple[pd.DataFrame, str]:
    data, _ = calendar_columns(df)
    cols = describe_columns(data, units or {}, {})
    if step.kind == "cutoff":
        change = followup.Change(kind="filter", column=step.column, op=step.op, value=step.value)
        if step.value is None or not math.isfinite(step.value):
            raise Unusable("Enter a number for the cutoff.")
    else:
        change = followup.Change(kind="filter", column=step.column, keep=step.keep, drop=step.drop)
    try:
        change = followup.validate(change, data, cols, step.column or "")
    except followup.Missing as exc:
        raise Unusable(str(exc)) from None
    keep = followup.mask(change, data)
    out = df.loc[keep.values].reset_index(drop=True)
    return out, followup.describe(change, len(out), len(df))


def apply(df: pd.DataFrame, units: dict, item: Interpretation, base: dict,
          steps: list[Step]) -> tuple[pd.DataFrame, Interpretation, dict, list[str]]:
    """Run the steps on the original rows. Returns rows, reading, choice and plain labels."""
    data, labels = df, []
    choice = dict(base)
    # Only the latest time window counts, and it is cut from the original rows, so a wider
    # window after a narrower one widens again.
    windows = [s for s in steps if s.kind == "window"]
    steps = windows[-1:] + [s for s in steps if s.kind != "window"]
    for step in steps:
        if step.kind == "window":
            axis = time_axis(data)
            if not axis or axis["column"] != step.column:
                raise Unusable("These rows have no time column to narrow.")
            col = data[step.column]
            if axis["kind"] == "year":
                x = pd.to_numeric(col, errors="coerce")
                keep = pd.Series(True, index=data.index)
                if step.start:
                    keep &= x >= int(step.start[:4])
                if step.end:
                    keep &= x <= int(step.end[:4])
            else:
                stamp = col.astype(str).str[:10]
                keep = pd.Series(True, index=data.index)
                if step.start:
                    keep &= stamp >= step.start[:10]
                if step.end:
                    keep &= stamp <= step.end[:10]
            data = data[keep.fillna(False)].reset_index(drop=True)
            if data.empty:
                raise Unusable("No rows fall inside that time window.")
            window = f"{step.start or 'start'} to {step.end or 'latest'}"
            # The rows are already cut to the window: the reading's own dates must not cut them again.
            item = item.model_copy(update={"time": item.time.model_copy(update={
                "start": None, "end": None, "chosen": window, "default_used": False})})
            labels.append(f"{human(step.column).capitalize()}: {window}")
        elif step.kind in ("filter", "cutoff"):
            data, label = _filter(data, units, step)
            labels.append(label)
        elif step.kind == "measure":
            if step.column not in numeric_columns(data):
                raise Unusable(f"“{step.column}” is not a measured number in this table.")
            choice["column"] = step.column
            item = item.model_copy(update={"measure": human(step.column), "unit": units.get(step.column) or ""})
            labels.append(f"Measuring {human(step.column, units.get(step.column))}")
        elif step.kind == "group":
            if step.column not in data.columns or not 2 <= data[step.column].nunique() < len(data):
                raise Unusable(f"{human(step.column or '').capitalize()} does not split these rows into groups.")
            choice.update(answer_by=step.how or "sum", group=step.column)
            item = item.model_copy(update={"comparison": "rank", "entities": [],
                                           "direction": item.direction or "highest"})
            labels.append(f"{'Totals' if (step.how or 'sum') == 'sum' else 'Averages'} by {human(step.column)}")
        elif step.kind == "compare":
            key = key_column(data)
            present = set(data[key].dropna().astype(str)) if key else set()
            names = [v for v in (step.values or []) if v in present]
            if not names:
                raise Unusable("Pick rows that are in this table to compare.")
            entities = [Entity(name=n, kind="other", status="real", named=True) for n in names]
            item = item.model_copy(update={"entities": entities,
                                           "comparison": "versus" if len(names) > 1 else "lookup"})
            labels.append(("Comparing " + " vs ".join(names)) if len(names) > 1 else f"Only {names[0]}")
        elif step.kind == "direction":
            item = item.model_copy(update={"direction": step.direction or "highest", "comparison": "rank",
                                           "entities": [e for e in item.entities if e.kind != "other"]})
            labels.append("Lowest first" if step.direction == "lowest" else "Highest first")
    return data, item, choice, labels


def read_fact(df: pd.DataFrame, units: dict, item: Interpretation, choice: dict) -> dict | None:
    return quick.frame_fact(df, units, item, choice.get("column"), choice.get("answer_by", "value"),
                            choice.get("group"))


def table_of(fact: dict) -> dict:
    table = pd.DataFrame(fact["rows"]).head(8).astype(object)
    return {"columns": [str(c) for c in table.columns], "rows": table.where(table.notna(), None).values.tolist()}


def _same(a: str, b: str) -> bool:
    return " ".join(str(a).split()) == " ".join(str(b).split())


def base_choice(df: pd.DataFrame, units: dict, item: Interpretation, column: str | None, line: str) -> dict:
    """How the shown answer was read from these rows: the reading that reproduces its sentence.
    Python re-reads the rows each way and keeps the one whose sentence matches; otherwise a plain value."""
    tries = [{"column": column, "answer_by": "value", "group": None}]
    labels = quick.label_columns(df, numeric_columns(df))
    for how in ("sum", "mean"):
        tries += [{"column": column, "answer_by": how, "group": g} for g in labels]
        tries.append({"column": column, "answer_by": how, "group": None})
    tries.append({"column": column, "answer_by": "count", "group": None})
    for choice in tries:
        try:
            fact = read_fact(df, units, item, choice)
        except (ValueError, KeyError, TypeError):
            continue
        if fact and line and (_same(fact["line"], line) or _same(fact["line"], line.split("— ", 1)[-1])):
            return choice
    return tries[0]


# ---------------------------------------------------------------------------
# Calculations: the person's own numbers
# ---------------------------------------------------------------------------

def _dec(text: str) -> Decimal | None:
    try:
        return Decimal(str(text).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _operands(plan: Decision) -> list[tuple[str, str]]:
    """(operand text, what it is) for every literal number the plan uses."""
    out = []
    for step in plan.steps:
        literal = [token for token in (step.a, step.b) if NUMBER.fullmatch(numeric_text(token or "").strip())]
        for index, token in enumerate(literal):
            # A model labels the operation, not each operand. Distinguish the
            # controls when both operands would otherwise have identical labels.
            label = step.label
            if len(literal) == 2:
                if step.op in ("increase_percent", "decrease_percent", "percent_of"):
                    role = ("amount", "percentage")[index]
                else:
                    role = ("first input", "second input")[index]
                label = f"{label} — {role}"
            out.append((token, label))
    if plan.prices:
        p = plan.prices
        for name, price, qty in zip(p.names, p.prices, p.quantities):
            out += [(price, f"{name}: price"), (qty, f"{name}: quantity")]
    if plan.finance:
        f = plan.finance
        first = {"loan_payment": "Amount borrowed", "savings": "Deposit each period", "growth": "Starting amount"}[f.kind]
        out += [(f.amount, first), (f.rate, "Interest rate (% a year)"), (f.years, "Years")]
        if f.kind == "savings" and f.start.strip() not in ("", "0"):
            out.append((f.start, "Starting balance"))
    if plan.crossover:
        for o in plan.crossover.options:
            out += [(o.fixed_fee, f"{o.name}: fixed fee"), (o.per_use, f"{o.name}: per {plan.crossover.unit[:-1] or 'use'}")]
    return out


def calc_inputs(plan: Decision, context: str) -> list[dict]:
    """The numbers the person typed that the calculation uses, with what each one is."""
    asked = {_dec(n) for n in NUMBER.findall(numeric_text(context))}
    seen, out = set(), []
    operands = _operands(plan)
    roles = {}
    for token, label in operands:
        value = _dec(numeric_text(token))
        if value is not None and value.is_finite():
            roles.setdefault(value, set()).add(label)
    for token, label in operands:
        value = _dec(numeric_text(token))
        # A value-keyed control cannot independently edit two different roles.
        # Do not offer an ambiguous control instead of silently editing both.
        if value is None or not value.is_finite() or value not in asked or value in seen or len(roles[value]) != 1:
            continue
        seen.add(value)
        out.append({"value": format(value.normalize(), "f") if value == value.to_integral() else str(value),
                    "label": label})
    return out


def remember_calc(plan: Decision, context: str) -> dict | None:
    """Keep a calculation so its inputs can be changed. None when it uses none of the person's numbers."""
    inputs = calc_inputs(plan, context)
    if not inputs:
        return None
    return {"calc_id": CALCS.put((plan, context)), "inputs": inputs}


# A number standing alone: not the digit of a step name like s1 or {p2}.
LONE = re.compile(r"(?<![\w{.])" + NUMBER.pattern + r"(?![\w}])")


def _swap(text: str, replacements: dict[Decimal, str]) -> str:
    """Replace original tokens once: a changed value cannot become another input."""
    def one(m):
        return replacements.get(_dec(m.group(0)), m.group(0))
    return LONE.sub(one, text)


def recalc_with_plan(plan: Decision, context: str, inputs: dict[str, str]) -> tuple[str, dict | None, Decision]:
    """Apply simultaneous input edits to the original plan, then calculate in Python."""
    allowed = {_dec(i["value"]) for i in calc_inputs(plan, context)}
    replacements = {}
    for old_text, new_text in inputs.items():
        old, new = _dec(old_text), _dec(new_text)
        if old is None or not old.is_finite() or old not in allowed or new is None or not new.is_finite() or abs(new) > Decimal("1e12"):
            raise Unusable("Only the supplied calculation inputs can be changed, and each must be a finite number.")
        if old != new:
            replacements[old] = format(new.normalize(), "f")
    text = _swap(numeric_text(context), replacements)

    def walk(value):
        if isinstance(value, str):
            if value.strip().lower() in SMALL:
                value = numeric_text(value)
            return _swap(value, replacements)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        return value

    data = walk(plan.model_dump())
    # These are structural conversion constants, not editable inputs. The
    # rate or duration can have the same numeric value by coincidence.
    if plan.finance:
        data["finance"]["per_year"] = plan.finance.per_year
        if plan.finance.start.strip() in ("", "0"):
            data["finance"]["start"] = plan.finance.start
    if plan.prices:
        data["prices"]["scale"] = plan.prices.scale
    # Generated sentence templates may spell out changed inputs ("Three items").
    # Normalize only changed number words and do not replace step placeholders.
    if replacements and plan.answer:
        def changed_word(m):
            number = SMALL.get(m.group(0).lower())
            return str(number) if number is not None and Decimal(number) in replacements else m.group(0)
        data["answer"] = _swap(re.sub(r"\b[a-z]+\b", changed_word, plan.answer, flags=re.I), replacements)
    try:
        updated = Decision.model_validate(data)
        line, table = calculate(updated, text)
        return line, table, updated
    except (ValueError, DecimalException, ValidationError) as exc:
        raise Unusable(f"That calculation does not work with these numbers ({exc}).") from None


def recalc(plan: Decision, context: str, inputs: dict[str, str]) -> tuple[str, dict | None]:
    line, table, _ = recalc_with_plan(plan, context, inputs)
    return line, table


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def register(app, *, store, discovery, parse):

    def load(next_: dict) -> tuple[pd.DataFrame, dict, str | None]:
        if next_.get("kind") == "catalogue":
            entry = get_entry(str(next_.get("entry_id")))
            if entry is None:
                raise HTTPException(404, "That source is no longer listed.")
            try:
                fetched = fetch_entry(entry.id, dict(next_.get("params") or {}), app.state.http)
            except SourceFetchError as exc:
                raise HTTPException(502, f"Could not load the data again: {exc}") from None
            return pd.DataFrame(fetched.rows, columns=fetched.columns), dict(fetched.units or {}), next_.get("numeric")
        if next_.get("kind") == "web":
            try:
                item = discovery.get(str(next_.get("preview_id")))
            except (LookupError, KeyError):
                item = None
            if not item:
                raise HTTPException(404, "That table expired; ask again.")
            return parse(csv_bytes(item["rows"])), {}, None
        if next_.get("kind") == "rows":
            held = ROWS.get(str(next_.get("rows_id")))
            if held is None:
                raise HTTPException(404, "This answer expired; ask again to adjust it.")
            return held["frame"].copy(), dict(held["units"]), held["numeric"]
        raise HTTPException(422, "This answer has no table behind it to adjust.")

    def dated(saved: dict, data: pd.DataFrame, line: str) -> str:
        """Keep the "YEAR — " lead the shown answer had, with the year of the rows now used."""
        col = saved.get("year_lead")
        if not col or col not in data.columns or data[col].nunique() != 1 or re.match(r"\d{4} — ", line):
            return line
        year = data[col].iloc[0]
        return f"{int(year) if isinstance(year, float) and year.is_integer() else year} — {line}"

    def respond(saved: dict, steps: list[Step]) -> dict:
        df, units = saved["frame"], saved["units"]
        try:
            data, item, choice, labels = apply(df, units, saved["item"], saved["base"], steps)
            fact = read_fact(data, units, item, choice)
        except Unusable as exc:
            return {"status": "unusable", "message": str(exc)}
        axis = time_axis(df)   # the window control always spans the original rows
        if fact is None:
            return {"status": "missing", "line": "After these changes there is no single value to read from the rows "
                                                 f"left ({len(data)} rows). Undo the last change or try another.",
                    "labels": labels, "rows": len(data), "controls": controls(data, units, choice.get("column"), None, axis)}
        return {"status": "answered", "line": dated(saved, data, fact["line"]), "kind": fact["kind"], "labels": labels,
                "rows": len(data), "table": table_of(fact), "note": fact.get("scope"),
                "controls": controls(data, units, choice.get("column"), fact, axis)}

    @app.post("/brain/adjust/open")
    def adjust_open(body: OpenAsk):
        try:
            item = Interpretation.model_validate_json(json.dumps(
                __import__("brain.routes", fromlist=["reading_in"]).reading_in(body.reading)))
        except ValidationError:
            raise HTTPException(422, "The reading is not valid; ask the question again.") from None
        df, units, column = load(body.next)
        if df.empty:
            raise HTTPException(422, "The table behind this answer is empty.")
        if column not in numeric_columns(df):
            from .routes import measure_column
            column = measure_column(df, item)
        base = base_choice(df, units, item, column, body.line)
        info = store.upload(to_csv_bytes(df), None)
        store.set_units(info["dataset_id"], units)
        saved = {"frame": df, "units": units, "item": item, "base": base, "question": body.question,
                 "dataset_id": info["dataset_id"],
                 "year_lead": next((c for c in ("year", "Year") if c in df.columns and df[c].nunique() == 1
                                    and body.line.startswith(f"{df[c].iloc[0]} — ")), None)}
        adjust_id = ANSWERS.put(saved)
        out = respond(saved, [])
        return {"adjust_id": adjust_id, "dataset_id": info["dataset_id"], **out}

    @app.post("/brain/adjust")
    def adjust(body: AdjustAsk):
        saved = ANSWERS.get(body.adjust_id)
        if saved is None:
            raise HTTPException(404, "This answer expired; ask again to adjust it.")
        return respond(saved, body.steps)

    @app.post("/brain/adjust/text")
    def adjust_text(body: TextAsk):
        """A typed tweak ("only Europe", "by month", "what about rebounds") becomes one step,
        read by the partner's follow-up rules (model only when no rule fits) and checked
        against the current rows."""
        saved = ANSWERS.get(body.adjust_id)
        if saved is None:
            raise HTTPException(404, "This answer expired; ask again to adjust it.")
        try:
            data, _, _, _ = apply(saved["frame"], saved["units"], saved["item"], saved["base"], body.steps)
        except Unusable as exc:
            return {"status": "unusable", "message": str(exc)}
        cal, _ = calendar_columns(data)
        cols = describe_columns(cal, saved["units"], {})
        try:
            change = followup.rules(body.text, cal, cols)
            if change is None:
                change = followup.ask_model(app.state.llm, saved["question"], body.text, cal, cols)
            change = followup.validate(change, cal, cols, body.text)
        except followup.Missing as exc:
            return {"status": "unusable", "message": str(exc)}
        except ProviderError:
            return {"status": "unusable", "message": "Use a control above, or a direct wording such as “only …”, "
                                                     "“without …” or “by …”."}
        if change.column not in data.columns:
            return {"status": "unusable", "message": f"{human(change.column).capitalize()} is worked out from the dates; "
                                                     "use the time window instead."}
        if change.kind == "measure":
            step = Step(kind="measure", column=change.column)
        elif change.kind == "group":
            step = Step(kind="group", column=change.column, how="sum")
        elif change.op is not None:
            step = Step(kind="cutoff", column=change.column, op=change.op, value=change.value)
        else:
            step = Step(kind="filter", column=change.column, keep=change.keep, drop=change.drop)
        return {"status": "step", "step": step.model_dump(exclude_none=True)}

    @app.post("/brain/adjust/calc")
    def adjust_calc(body: CalcAsk):
        saved = CALCS.get(body.calc_id)
        if saved is None:
            raise HTTPException(404, "This calculation expired; ask again to change its numbers.")
        plan, context = saved
        try:
            line, table, updated = recalc_with_plan(plan, context, body.inputs)
        except Unusable as exc:
            return {"status": "unusable", "message": str(exc)}
        # Rebuild the chart from the recalculated values, never from the old
        # answer. Rendering failure cannot invalidate a successful calculation.
        chart = None
        try:
            from .charts import calculation
            chart = calculation(updated, table)
            json.dumps(chart, allow_nan=False)
        except Exception:
            chart = None
        return {"status": "answered", "line": line, "table": table, "chart": chart}
