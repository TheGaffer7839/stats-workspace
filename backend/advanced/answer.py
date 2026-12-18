"""Resolve question references against real columns, then require a dry-run suggestion."""
import re

from pydantic import Field

from contract import Model
from llm.planning import PROBABILITY
from textdata.units import threshold_from_question
from . import DAYS, GROUPABLE, MAX_LEVELS, MEASURES, SMALL_GROUP, describe_columns, human, suggest
from .calendar import calendar_columns


class Question(Model):
    question: str = Field(min_length=1, max_length=400)


def position(text, label):
    phrase = str(label).lower().replace("_", " ").strip()
    match = re.search(r"(?<!\w)" + re.escape(phrase) + r"s?(?!\w)", text)
    return match.start() if match else None


def missing(message):
    return {"status": "missing", "headline": message, "result": None, "caveats": []}


def choose(df, units, question, dataset_hash, *, value=None, group=None):
    """value / group: a validated follow-up's measure or grouping column."""
    forced_value, forced_group = value, group
    q = question.lower().replace("_", " ")
    data, derived = calendar_columns(df)
    cols = describe_columns(data, units, {})
    measures = [c["name"] for c in cols if c["type"] in MEASURES]
    named = [m for m in measures if position(q, m) is not None or
             position(q, human(m, units.get(m))) is not None]
    if forced_value in measures:
        named = [forced_value]
    value = named[0] if named else measures[0] if len(measures) == 1 else None
    if not value:
        return missing("Name the measurement to compare or add a numeric column for it. "
                       "Available measurements: " + (", ".join(measures) or "none") + ".")
    unit = units.get(value)
    # Name a missing predictor when the question identifies it explicitly.
    predictor = re.search(r"\b(?:who|with|does)\s+([a-z]+)\s+(?:longer|more|less|predict|affect|influence)\b", q)
    if predictor and not any(predictor[1] in c.lower().split("_") for c in data.columns):
        return missing(f"Record {predictor[1]} alongside {value} for each observation so the two can be compared.")
    days = [d for d in DAYS if position(q, d) is not None]
    if days and not any(c["weekday"] for c in cols):
        return missing(f"Add a date or weekday for each {value} observation, including "
                       + " and ".join(d.title() for d in days) + ".")
    groups = {}
    for col in cols:
        name = col["name"]
        if col["type"] not in GROUPABLE or col["levels"] > MAX_LEVELS:
            continue
        hits = []
        for label in data[name].dropna().astype(str).unique():
            pos = position(q, label)
            if pos is not None:
                hits.append((pos, label))
        if col["weekday"] and days:
            absent = set(days) - {label.lower() for _, label in hits}
            if absent and not any(other["weekday"] and other != col for other in cols):
                return missing(f"Include {value} observations for " +
                               " and ".join(sorted(d.title() for d in absent)) + ".")
        if hits or position(q, name) is not None:
            groups[name] = [label for _, label in sorted(hits)]
    if forced_group in data.columns:
        groups = {forced_group: groups.get(forced_group, [])}
        named = named or [value]
    group = max(groups, key=lambda g: len(groups[g]), default=None)
    levels = groups.get(group, [])
    threshold = threshold_from_question(question, unit)
    if threshold and threshold[2].startswith(("at least", "at most")):
        return missing(f"Choose a strict above or below cutoff for {value}. The available test excludes ties.")
    focus = None
    derive = None
    notes = []
    params = {}
    if threshold and (PROBABILITY.search(q) or re.search(r"\b(how often|share|percent|how many)\b", q)):
        method = "empirical_threshold"
        if len(levels) == 1:
            label = levels[0]
            n = int(data.loc[data[group].astype(str) == label, value].count())
            if n < SMALL_GROUP:
                notes.append(f"{label.capitalize()} has n={n}. This is an overall frequency, "
                             f"not a forecast. Collect more observations for {label.capitalize()}.")
            else:
                method, focus = "conditional_probability", group
                params["condition_value"] = label
    elif PROBABILITY.search(q):
        return missing(f"Specify a cutoff for {value} and provide repeated observations of that measurement.")
    elif group and (named or len(levels) == 2 and re.search(
            r"\b(vs|versus|compare|higher|lower|stronger|weaker|different|than)\b", q)):
        if len(levels) > 2 and len(levels) != data[group].nunique():
            return missing(f"Name two {group} levels for a direct comparison, or ask about all groups.")
        focus = group
        if len(levels) == 1:
            return missing(f"Name a second {group} to compare with {levels[0]} and include at least two {value} readings for each.")
        if len(levels) == 2:
            params.update(group_a=levels[0], group_b=levels[1])
            if data[group].nunique() > 2:
                derive = {"levels": [group, *levels]}
                df = df.loc[data[group].astype(str).isin(levels)]
        method = "welch_t" if len(levels) == 2 or data[group].nunique() == 2 else "one_way_anova"
        if group in derived and value == "rate":
            notes.append("Consecutive daily rates are not independent, so this interval is optimistic.")
    elif len(named) == 2:
        method, focus = "pearson", named[1]
    elif named and re.search(r"\b(trend|over time|per year)\b", q):
        method = "linear_trend"
    elif named and re.search(r"\b(average|mean|typical|summary)\b", q) and not re.search(r"\b(by|than|between|for)\b", q):
        method = "describe"
    else:
        return missing(f"Add the comparison variable alongside {value}, one row per observation. "
                       "Available columns: " + ", ".join(data.columns) + ".")
    options = suggest(df, units, numeric=value, dataset_hash=dataset_hash, focus=focus, method=method,
                      threshold=threshold[0] if threshold else None,
                      direction=threshold[1] if threshold else "above")
    if not options["suggestions"]:
        if group:
            return missing(f"Provide at least two usable {value} measurements per {group} "
                           "and variation within the groups.")
        if method == "linear_trend":
            return missing(f"Provide {value} on at least three distinct dates.")
        return missing(f"Provide more complete, varying observations of {value}" +
                       (f" and {focus} together." if focus else "."))
    choice = options["suggestions"][0]
    choice["params"].update(params)
    choice["derive"] = derive
    choice["caveats"] = notes + [c for c in choice["caveats"]
                                  if not (notes and c.startswith("Consecutive daily"))]
    return {"status": "answered", "suggestion": choice, "unit": unit, "group": group,
            "weekday": any(c["name"] == group and c["weekday"] for c in cols),
            "caveats": choice["caveats"], "phrase": threshold[2] if threshold else None}


def present(selection, result):
    if result.status in ("blocked", "error"):
        return missing(result.error)
    s = selection["suggestion"]
    roles = s["column_roles"]
    method = s["method"]
    stats = {v.name: v for v in result.stats}
    unit = " " + selection["unit"] if selection["unit"] else ""
    value = human(roles.get("value", ""))
    phrase = selection.pop("phrase")
    if method == "welch_t":
        a, b = [g.label for g in result.design.groups]
        diff = stats["mean_difference"]
        ci = diff.ci
        if roles["group"] == "class_time" and value == "score":
            subject = f"{a.capitalize()} classes scored"
            other = f"{b} classes"
        elif roles["group"] == "weekday":
            subject = f"The {value} on {a}s was"
            other = f"on {b}s"
        else:
            subject = f"The {value} for {a} was"
            other = f"for {b}"
        direction = "lower" if diff.value < 0 else "higher"
        if diff.value == 0:
            headline = f"{a} and {b} had the same average {value}"
        else:
            headline = f"{subject} {abs(diff.value):.3g}{unit} {direction} on average than {other}"
        if ci:
            lo, hi = (-ci.upper, -ci.lower) if diff.value < 0 else (ci.lower, ci.upper)
            if lo <= 0 <= hi:
                headline += f" ({ci.level:.0%} CI for {a} minus {b}: {ci.lower:.3g} to {ci.upper:.3g})"
                selection["caveats"].append("The interval includes zero. These data do not establish a difference.")
            else:
                headline += f" ({ci.level:.0%} CI {lo:.3g} to {hi:.3g} {direction})"
        headline += "."
    elif method == "empirical_threshold":
        k, n = stats["count"].value, stats["n"].value
        sample = "days" if selection["weekday"] else "observations"
        headline = f"{k} in {n} recorded {sample} had {phrase} ({stats['probability'].value:.1%} overall)."
    elif method == "conditional_probability":
        label = s["params"]["condition_value"]
        headline = f"For {label}, the observed share at {phrase} was {stats['probability_given_' + label].value:.1%}."
    elif method == "pearson":
        r = stats["r"].value
        direction = "positive" if r > 0 else "negative" if r < 0 else "zero"
        headline = f"{roles['x']} and {roles['y']} showed a {direction} linear correlation (r = {r:.3g})."
    elif method == "linear_trend":
        slope = stats["slope"]
        headline = f"The fitted change in {value} was {slope.value:.4g}{unit} {slope.unit or ''}."
    elif method == "one_way_anova":
        finding = "Evidence of differences" if result.test.p < 0.05 else "No clear evidence of differences"
        headline = f"{finding} in average {value} across {roles['group']} groups (p = {result.test.p:.3g})."
    else:
        headline = f"The average {value} was {stats['mean'].value:.4g}{unit}."
    selection.pop("weekday")
    return {**selection, "headline": headline, "result": result}
