"""Advanced mode: which registry methods fit a stored dataset, and what is missing.

Deterministic only. Column types and the data's shape come from the
catalogue schema, the text-entry units and the values themselves. A method
is offered only when the registry's own roles can be filled (the planner's
validate_candidate) AND a dry run on the actual rows is not blocked; dry runs
are never stored, so they do not count as tests. Anything that cannot run
becomes a plain "what's missing" card that says what would fix it. Nothing
here calls a model or the network.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

import pandas as pd

from .calendar import calendar_columns
from pydantic import Field, JsonValue

from contract import Design, Model, Sampling, Variable, optional
from llm.planning import Candidate, Plan, Proposal, validate_candidate
from registry import METHODS
from sources import build_grid, sufficiency

SMALL_GROUP = 5
MAX_LEVELS = 16
MAX_OFFERED = 14

COLUMN_TYPES = ("number", "count", "category", "yes/no", "date/time",
                "duration", "money", "place", "rank", "text")
MEASURES = {"number", "count", "duration", "money"}
GROUPABLE = {"category", "yes/no", "place", "date/time"}

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_WORDS = set(DAYS) | {d[:3] for d in DAYS}
DURATION_UNITS = {"s", "sec", "secs", "min", "mins", "h", "hr", "hrs", "seconds",
                  "minutes", "hours", "days"}
MONEY_UNITS = {"$", "€", "£", "usd", "eur", "gbp"}
DATE_RE = re.compile(r"\d{4}-\d{2}(-\d{2})?([ T].*)?")
YEAR_RE = re.compile(r"\d{4}")
YESNO = {"yes", "no", "true", "false", "y", "n"}
TIME_WORDS = {"date", "time", "month", "year", "week", "period", "timestamp",
              "season", "cohort", "quarter", "datetime"}
PLACE_WORDS = {"place", "city", "country", "region", "location", "town", "state",
               "county", "venue", "site", "area"}
RANK_WORDS = {"rank", "ranking", "position"}
COUNT_WORDS = {"count", "n", "number", "num", "views", "visits", "goals", "clicks",
               "sales", "orders", "calls", "wins", "losses", "total", "successes",
               "trials", "freq", "frequency"}
ID_WORDS = {"id", "uuid", "code", "key"}


class SuggestRequest(Model):
    entry_id: str | None = optional()
    numeric: str | None = optional()
    threshold: float | None = optional()
    direction: Literal["above", "below"] = "above"


class PlanRequest(Model):
    session_id: str
    method: str
    column_roles: dict[str, str]
    params: dict[str, JsonValue] = Field(default_factory=dict)
    sampling: Sampling = "independent"
    question: str = Field(min_length=1, max_length=400)
    tells: str = Field(default="", max_length=400)
    derive: dict[str, list[str]] | None = optional()


# ---------------------------------------------------------------------------
# Column types and data shapes
# ---------------------------------------------------------------------------


def words(name: str) -> set[str]:
    return set(re.split(r"[^a-z0-9]+", name.lower())) - {""}


def human(name: str, unit: str | None = None) -> str:
    """Column name for a sentence, without a trailing unit suffix (talk_time_min → talk time)."""
    if unit and name.lower().endswith("_" + unit.lower()):
        name = name[: -len(unit) - 1]
    return name.replace("_", " ").strip()


def fmt(x: float) -> str:
    return f"{x:,.6g}" if abs(x) >= 1000 else f"{x:.6g}"


def is_weekday(s: pd.Series) -> bool:
    x = s.dropna().astype(str).str.strip().str.lower()
    return bool(not x.empty and x.isin(DAY_WORDS).all())


def column_type(name: str, s: pd.Series, unit: str | None, kind: str | None) -> tuple[str, str]:
    """One of COLUMN_TYPES plus a short reason."""
    x = s.dropna()
    w = words(name)
    u = (unit or "").strip().lower()
    if x.empty:
        return "text", "no values"
    if x.dtype.kind in "iuf":
        v = x.astype(float)
        integer = bool((v == v.round()).all())
        if set(v.unique()) <= {0.0, 1.0}:
            return "yes/no", "only 0 and 1"
        if u in DURATION_UNITS:
            return "duration", f"measured in {unit}"
        if u in MONEY_UNITS:
            return "money", f"amounts in {unit}"
        if w & RANK_WORDS and integer and v.min() >= 1:
            return "rank", "whole-number positions"
        if integer and v.between(1800, 2200).all() and (w & TIME_WORDS or kind == "category"):
            return "date/time", "year values"
        if kind == "category":
            return "category", "number codes for groups"
        if integer and v.min() >= 0 and (w & COUNT_WORDS or "views" in u or "count" in u):
            return "count", "whole-number counts"
        return "number", f"measured in {unit}" if unit else "numeric values"
    t = x.astype(str).str.strip()
    low = t.str.lower()
    if set(low.unique()) <= YESNO and low.nunique() == 2:
        return "yes/no", "yes/no answers"
    if is_weekday(t):
        return "category", "days of the week"
    if t.map(lambda v: bool(DATE_RE.fullmatch(v))).all():
        return "date/time", "dates"
    if t.map(lambda v: bool(YEAR_RE.fullmatch(v))).all():
        return "date/time", "years"
    if w & PLACE_WORDS:
        return "place", "place names"
    levels = t.nunique()
    if w & ID_WORDS or (t.is_unique and levels > MAX_LEVELS):
        return "text", "a different label on every row (an identifier)"
    if levels <= MAX_LEVELS or levels <= len(t) * 0.5:
        return "category", f"{levels} repeating labels"
    return "text", "free text"


def describe_columns(df: pd.DataFrame, units: dict, schema: dict) -> list[dict]:
    out = []
    for name in df.columns:
        spec = schema.get(name, {})
        unit = units.get(name) or spec.get("unit")
        kind, why = column_type(name, df[name], unit, spec.get("kind"))
        x = df[name].dropna()
        out.append({
            "name": name,
            "type": kind,
            "unit": unit,
            "why": why,
            "levels": int(x.astype(str).nunique()),
            "n": int(x.size),
            "weekday": kind == "category" and is_weekday(df[name]),
        })
    return out


def infer_shapes(df: pd.DataFrame, cols: list[dict]) -> list[dict]:
    out = []
    times = [c for c in cols if c["type"] == "date/time"]
    weekday = [c for c in cols if c["weekday"]]
    if times:
        out.append({"shape": "over time",
                    "why": f"{human(times[0]['name'])} holds {times[0]['why']}"})
    elif weekday:
        out.append({"shape": "over time",
                    "why": f"rows are days of the week ({human(weekday[0]['name'])})"})
    if any(c["type"] == "rank" for c in cols):
        out.append({"shape": "rankings", "why": "a column holds positions (1, 2, 3, …)"})
    counts = [c for c in cols if c["type"] == "count"]
    keyed = [c for c in cols if c["type"] in ("category", "place") and c["levels"] == len(df)]
    if counts and keyed:
        out.append({"shape": "counts by category",
                    "why": f"one {human(keyed[0]['name'])} per row with a count in {human(counts[0]['name'])}"})
    repeated_time = [c for c in times if c["levels"] < c["n"]]
    outcomes = [c for c in cols if c["type"] == "yes/no"]
    if repeated_time or outcomes:
        what = (f"several rows share a {human(repeated_time[0]['name'])}" if repeated_time
                else f"each row records whether {human(outcomes[0]['name'])} happened")
        out.append({"shape": "events", "why": what})
    ids = [c for c in cols if c["type"] == "text" and c["levels"] == c["n"] == len(df)]
    if ids:
        out.append({"shape": "entities with attributes",
                    "why": f"one {human(ids[0]['name'])} per row, described by the other columns"})
    if not out:
        out.append({"shape": "entities with attributes",
                    "why": "each row is one observation described by its columns"})
    return out


# ---------------------------------------------------------------------------
# Candidate methods, phrased as questions
# ---------------------------------------------------------------------------


def nice(x: float) -> float:
    if x == 0 or not math.isfinite(x):
        return 0.0
    return round(x, 2 - int(math.floor(math.log10(abs(x)))))


def candidates(df, cols, value, threshold, direction, unit) -> list[dict]:
    by = {c["name"]: c for c in cols}
    measures = [c["name"] for c in cols if c["type"] in MEASURES]
    groups = [c["name"] for c in cols
              if c["type"] in GROUPABLE and 2 <= c["levels"] <= MAX_LEVELS and c["name"] != value]
    times = [c["name"] for c in cols if c["type"] == "date/time" and c["name"] != value]
    times.sort(key=lambda n: -by[n]["levels"])  # finest time column first
    binaries = [c["name"] for c in cols if c["type"] == "yes/no" and c["name"] != value]
    others = [m for m in measures if m != value]
    out: list[dict] = []
    V = human(value, unit) if value else ""

    def add(method, roles, question, tells, family, params=None, derive=None, sampling="independent"):
        key = method + ":" + "|".join(f"{k}={v}" for k, v in sorted(roles.items()))
        if any(c["key"] == key for c in out):
            return
        out.append({"key": key, "method": method, "column_roles": roles,
                    "params": params or {}, "question": question, "tells": tells,
                    "family": family, "derive": derive, "sampling": sampling})

    if value:
        for t in times[:1]:
            span = "over time" if words(t) & {"date", "time", "timestamp", "datetime", "day"} else f"across {human(t)}s"
            add("linear_trend", {"time": t, "value": value},
                f"Is {V} drifting up or down {span}?",
                f"The average change in {V} per year with an interval, and how well a straight line fits.",
                "trend", sampling="repeated")
        for g in dict.fromkeys(groups[:3] + [g for g in groups if by[g].get("derived")]):
            G = human(g)
            levels = [str(v) for v in df[g].dropna().astype(str).unique()]
            if len(levels) == 2:
                a, b = sorted(levels)
                add("welch_t", {"value": value, "group": g},
                    f"Is {V} different between {a} and {b}?",
                    f"The gap in average {V} between the two {G} groups, with an interval and a p-value (Welch's t-test, no equal-spread assumption).",
                    "groups")
                add("mann_whitney", {"value": value, "group": g},
                    f"Does {V} tend to run higher for {a} or {b}?",
                    "Compares the two groups by rank, so a few extreme values cannot drive the answer (Mann-Whitney).",
                    "groups")
            else:
                add("one_way_anova", {"value": value, "group": g},
                    f"Does average {V} differ across {G} ({len(levels)} groups)?",
                    "Whether at least one group's average differs, and how much of the spread the groups explain (one-way ANOVA).",
                    "groups")
                add("kruskal", {"value": value, "group": g},
                    f"Do some {G} groups run higher than others?",
                    "The same question by rank, without assuming bell-shaped data (Kruskal-Wallis).",
                    "groups")
        if len(groups) >= 2:
            g1, g2 = groups[:2]
            add("two_way_anova", {"factor_A": g1, "factor_B": g2, "value": value},
                f"Do {human(g1)} and {human(g2)} each shift {V}, and does one change the other's effect?",
                "Main effects of both columns and their interaction (two-way ANOVA).", "groups")
        for x in others[:3]:
            X = human(x)
            add("pearson", {"x": x, "y": value}, f"Do {V} and {X} move together?",
                "The strength and direction of a straight-line relationship (Pearson r) with an interval.",
                "scatter")
            add("spearman", {"x": x, "y": value}, f"When {X} is higher, is {V} higher too?",
                "The same in rank order, robust to outliers and curved relationships (Spearman's rho).",
                "scatter")
            add("ols_simple", {"x": x, "y": value}, f"How much does {V} change per unit of {X}?",
                f"A fitted line: the change in {V} for one more unit of {X}, with an interval.",
                "scatter")
        if len(others) >= 2:
            x1, x2 = others[:2]
            add("ols_multiple", {"x1": x1, "x2": x2, "y": value},
                f"How do {human(x1)} and {human(x2)} together relate to {V}?",
                "A regression with both predictors, each adjusted for the other.", "table")
        for b in binaries[:2]:
            add("logistic", {"x": value, "y": b}, f"Does {V} change the chance of {human(b)}?",
                f"How the odds of {human(b)} move as {V} rises (logistic regression).", "table")
    pairs = [(a, b) for i, a in enumerate(groups) for b in groups[i + 1:]]
    for a, b in pairs[:2]:
        A, B = human(a), human(b)
        derive = {"crosstab": [a, b]}
        count = "count" if "count" not in (a, b) else "n_rows"
        roles = {"row": a, "col": b, "count": count}
        add("chi_square", roles, f"Are {A} and {B} related?",
            f"Counts every {A} × {B} combination and tests whether the two are independent (chi-square).",
            "counts", derive=derive)
        if by[a]["levels"] == 2 and by[b]["levels"] == 2:
            add("fisher_exact", roles, f"Are {A} and {B} related (exact test)?",
                "The same question for a 2×2 table without a large-sample approximation (Fisher's exact test).",
                "counts", derive=derive)
    if value and threshold is not None:
        T = fmt(threshold) + (f" {unit}" if unit else "")
        params = {"threshold": float(threshold), "direction": direction}
        add("empirical_threshold", {"value": value}, f"How often is {V} {direction} {T}?",
            "The observed share of rows past the threshold, with a Wilson interval.",
            "probability.threshold", params)
        for g in groups[:2]:
            add("conditional_probability", {"value": value, "condition": g},
                f"Does the chance of {V} {direction} {T} depend on {human(g)}?",
                "The share past the threshold within each group, with intervals; small groups are marked.",
                "probability.conditional", params)
        add("distribution_tail", {"value": value},
            f"What do fitted models say about {V} {direction} {T}?",
            "Normal, lognormal and gamma fits each give a chance; the spread between them shows how much the answer depends on the model.",
            "probability.tail", params)
    if value:
        add("describe", {"value": value}, f"What's typical for {V}, and how spread out is it?",
            "Mean, median, quartiles and range.", "describe")
        add("shapiro", {"value": value}, f"Is {V} roughly bell-shaped?",
            "A normality check (Shapiro-Wilk); it tells you which tests to trust.", "describe")
    return out


# ---------------------------------------------------------------------------
# Derived tables, dry runs and what's missing
# ---------------------------------------------------------------------------


def derive_table(df: pd.DataFrame, derive: dict | None) -> pd.DataFrame:
    if not derive:
        return df
    if set(derive) == {"levels"} and len(derive["levels"]) == 3:
        group, a, b = derive["levels"]
        if group not in df or a == b:
            raise ValueError("Choose two distinct levels of an existing group.")
        return df.loc[df[group].astype(str).isin([a, b])].copy()
    if set(derive) != {"crosstab"} or len(derive["crosstab"]) != 2:
        raise ValueError("Only a two-column crosstab can be derived.")
    a, b = derive["crosstab"]
    for name in (a, b):
        if name not in df:
            raise ValueError(f"Unknown column {name}")
    if a == b:
        raise ValueError("A crosstab needs two different columns.")
    t = df[[a, b]].dropna().astype(str)
    index = pd.MultiIndex.from_product(
        [sorted(t[a].unique()), sorted(t[b].unique())], names=[a, b])
    counts = t.groupby([a, b]).size().reindex(index, fill_value=0)
    count = "count" if "count" not in (a, b) else "n_rows"
    out = counts.rename(count).reset_index()
    out[count] = out[count].astype(int)
    return out


def group_counts(df: pd.DataFrame, value: str, group: str) -> list[tuple[str, int]]:
    rows = df[[value, group]].dropna()
    labels = rows[group].astype(str).str.strip()
    counts = labels.value_counts(sort=False)
    order = {k: i for i, k in enumerate(dict.fromkeys(labels))}
    return sorted(((str(k), int(v)) for k, v in counts.items()),
                  key=lambda kv: (kv[1], order[kv[0]]))


def plural(label: str) -> str:
    return label[:1].upper() + label[1:] + ("" if label.endswith("s") else "s")


def thin_text(group: str, counts, small, weekday) -> tuple[str, str]:
    G = human(group)
    need = f"at least {SMALL_GROUP} per group are needed"

    def rows(n):
        return f"{n} row" + ("" if n == 1 else "s")

    if len(small) == 1:
        label, n = small[0]
        missing = f"{label[:1].upper() + label[1:]} has {rows(n)}; {need}."
        fix = f"Add more {plural(label)}" if weekday else f"Add more rows where {G} is {label}"
    elif len(small) == len(counts):
        same = {n for _, n in small}
        shown = ", ".join(lab[:1].upper() + lab[1:] for lab, _ in small[:3])
        more = f" and {len(small) - 3} more" if len(small) > 3 else ""
        if len(same) == 1:
            what = "day" if weekday else f"{G} group"
            missing = f"Every {what} has only {rows(small[0][1])} ({shown}{more}); {need}."
        else:
            missing = f"Every {G} group has fewer than {SMALL_GROUP} rows ({shown}{more}); {need}."
        fix = ("Add more weeks so each day has 5 or more" if weekday
               else f"Add more rows for each {G}")
    else:
        listed = ", ".join(f"{lab[:1].upper() + lab[1:]} has {rows(n)}" for lab, n in small[:3])
        missing = f"{listed}; {need}."
        fix = (f"Add more {', '.join(plural(lab) for lab, _ in small[:2])}" if weekday
               else "Add more rows for those groups")
    fix += ", or compare weekdays vs weekends." if weekday else ", or merge small groups into larger ones."
    return missing, fix


def dry_run(df, cand, dataset_hash):
    """Run on the real rows without storing anything. Returns (result, error)."""
    data = derive_table(df, cand.get("derive"))
    validate_candidate(
        Candidate(method=cand["method"], why=cand["tells"] or "-",
                  column_roles=cand["column_roles"], params=cand["params"], rank=1),
        cand["sampling"], data)
    method = METHODS[cand["method"]]("advanced-dry-run", cand["question"], dataset_hash)
    design = Design(sampling=cand["sampling"], confirmed=True,
                    variables=[Variable(role=k, name=v) for k, v in cand["column_roles"].items()])
    result = method.run(data, design, dict(cand["params"]))
    if result.status == "blocked":
        return result, result.error or "The method refused these rows."
    return result, None


GROUP_ROLES = ("group", "condition", "factor_A", "factor_B")


def fix_for(cand, offered_methods) -> str:
    method = cand["method"]
    if method == "linear_trend":
        t = cand["column_roles"]["time"]
        if any(c["column_roles"].get("group") == t for c in offered_methods):
            return f"Add a third period, or compare the periods directly (offered above, by {human(t)})."
        return "Add rows for at least 3 different dates or periods."
    if method in ("pearson", "spearman", "kendall", "ols_simple", "ols_multiple"):
        return "Add more rows where both columns have values."
    if method == "logistic":
        return "Both outcomes (0 and 1) need enough rows; add more of the rarer one."
    if method in ("chi_square", "fisher_exact"):
        return "Add more rows so every combination is observed."
    return "Add more rows, or pick another column."


def suggest(df: pd.DataFrame, units: dict, entry=None, numeric=None, threshold=None,
            direction="above", dataset_hash="", *, focus=None, method=None) -> dict:
    df, derived = calendar_columns(df)
    schema = {s["name"]: s for s in (entry.schema if entry else [])}
    cols = describe_columns(df, units or {}, schema)
    for col in cols:
        if col["name"] in derived:
            col.update(derived=True, why=derived[col["name"]])
    if focus:
        cols.sort(key=lambda c: c["name"] != focus)
    by = {c["name"]: c for c in cols}
    measures = [c["name"] for c in cols if c["type"] in MEASURES]
    value = None
    for name in (numeric, entry.primary.get("numeric") if entry else None):
        if name in by and by[name]["type"] in MEASURES | {"rank"}:
            value = name
            break
    value = value or (measures[0] if measures else None)
    unit = by[value]["unit"] if value else None
    if value is not None and threshold is None:
        x = pd.to_numeric(df[value], errors="coerce").dropna()
        threshold = nice(float(x.median())) if len(x) else None
    missing: list[dict] = []
    if entry is not None:
        enough = sufficiency(entry, df)
        if not enough["ok"]:
            missing.append({
                "key": "sufficiency", "kind": "sufficiency",
                "title": f"Enough rows from {entry.name}",
                "missing": "; ".join(enough["missing"]) + ".",
                "fix": f"Fetch a longer range so there are at least {enough['required_rows']} rows.",
                "methods": [],
            })
    if value is None:
        missing.append({
            "key": "no-measure", "kind": "structure",
            "title": "Anything measured",
            "missing": "No column holds numbers (amounts, counts, durations), so there is nothing to average, compare or threshold.",
            "fix": "Add a numeric column, or paste the table with its numbers.",
            "methods": [],
        })
    else:
        try:
            build_grid(df, value)
        except ValueError as exc:
            missing.append({
                "key": "grid", "kind": "grid",
                "title": f"A threshold view of {human(value, unit)}",
                "missing": str(exc),
                "fix": "Add more rows with a number in this column.",
                "methods": [],
            })
    offered, thin_cards, blocked = [], {}, []
    for cand in candidates(df, cols, value, threshold, direction, unit):
        roles = cand["column_roles"]
        if method and (method != cand["method"] or (focus and focus not in roles.values())):
            continue
        caveats: list[str] = []
        if roles.get("group") in derived:
            caveats.append(derived[roles["group"]] + ".")
            caveats.append("Consecutive daily observations may not be independent, so the interval may be optimistic.")
        blocked_by_thin = False
        group = next((roles[r] for r in GROUP_ROLES if r in roles), None)
        if group and value and cand["family"] != "counts":
            counts = group_counts(df, value, group)
            small = [(lab, n) for lab, n in counts if n < SMALL_GROUP]
            floor = SMALL_GROUP if cand["method"] == "conditional_probability" else 2
            if small:
                card = thin_cards.setdefault(group, {
                    "key": f"thin:{group}", "kind": "small-n",
                    "title": f"Comparing {human(value, unit)} across {human(group)}",
                    "groups": [{"label": lab, "n": n} for lab, n in counts],
                    "methods": [],
                })
                card["missing"], card["fix"] = thin_text(group, counts, small, by[group]["weekday"])
                if all(n < floor for _, n in counts) or (floor == 2 and any(n < 2 for _, n in small)):
                    blocked_by_thin = True
                    card["methods"].append(cand["method"])
                else:
                    caveats.append(card["missing"])
        if blocked_by_thin:
            continue
        try:
            result, error = dry_run(df, cand, dataset_hash)
        except Exception as exc:  # noqa: BLE001 — any refusal is reported, never hidden
            result, error = None, str(exc)
        if error:
            blocked.append((cand, error))
            continue
        for a in result.assumptions:
            if a.passed is False and a.check not in ("Eligibility",):
                caveats.append(a.detail)
        caveats.extend(result.data_issues.warnings if result.data_issues else [])
        offered.append({**cand, "caveats": list(dict.fromkeys(caveats))[:3]})
    for cand, error in blocked:
        missing.append({
            "key": "blocked:" + cand["key"], "kind": "blocked",
            "title": cand["question"],
            "missing": error[:300],
            "fix": fix_for(cand, offered),
            "methods": [cand["method"]],
        })
    for card in thin_cards.values():
        if "conditional_probability" in card["methods"]:
            card["title"] += f", or the chance on one {human(card['key'][5:])}"
        if card["methods"]:
            missing.insert(0, card)
        elif card.get("missing"):
            missing.append({**card, "kind": "small-n-note",
                            "title": card["title"] + " (shown, marked small)"})
    return {
        "columns": cols,
        "shapes": infer_shapes(df, cols),
        "value": value,
        "threshold": None if threshold is None else
        {"column": value, "value": threshold, "direction": direction, "unit": unit},
        "suggestions": offered[:MAX_OFFERED],
        "missing": missing,
        "ranked_by": "rules",
        "n": int(len(df)),
    }


# ---------------------------------------------------------------------------
# Plan: the chosen suggestion goes through the same plan → confirm → run path
# ---------------------------------------------------------------------------


def make_plan(df: pd.DataFrame, body: PlanRequest) -> tuple[pd.DataFrame, Plan]:
    if body.method not in METHODS:
        raise ValueError("Unknown method")
    requested = set(body.column_roles.values()) | set((body.derive or {}).get("crosstab", []))
    if requested.difference(df.columns):
        df, _ = calendar_columns(df)
    data = derive_table(df, body.derive)
    candidate = Candidate(method=body.method, why=body.tells or "Chosen in Advanced mode.",
                          column_roles=body.column_roles, params=body.params, rank=1)
    validate_candidate(candidate, body.sampling, data)
    plan = Plan(
        plan_id=uuid4().hex,
        question=body.question,
        interpretation=body.tells or body.question,
        candidates=[candidate],
        proposed_design=Proposal(
            sampling=body.sampling,
            reasoning="Picked in Advanced mode from rules that matched the columns; checked like any planner candidate.",
        ),
        clarifying_questions=[],
        assumptions_to_state=(
            [f"Counts are a crosstab of {body.derive['crosstab'][0]} by {body.derive['crosstab'][1]} computed from the stored rows."]
            if body.derive and "crosstab" in body.derive else []
        ),
    )
    return data, plan


# ---------------------------------------------------------------------------
# Offline demo: synthetic students, no model, no network
# ---------------------------------------------------------------------------

DEMO_FILE = Path(__file__).resolve().parents[2] / "demo" / "students.csv"
DEMO = {
    "question": "Do afternoon classes score lower than morning classes?",
    "why": "Offline demo on 120 synthetic students (demo/students.csv). No model, no network.",
    "units": {"score": "points", "study_hours": "h"},
    "numeric": "score",
    "group": "class_time",
}


def demo_bytes() -> bytes:
    return DEMO_FILE.read_bytes()
