"""Classify before discovery. Only a small, fixed arithmetic vocabulary is executable."""

import operator
import re
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, DecimalException
from typing import Literal

from pydantic import Field

from contract import Model
from llm.client import structured


class Step(Model):
    label: str = Field(min_length=1, max_length=70)
    op: Literal[
        "add",
        "subtract",
        "multiply",
        "divide",
        "ceil",
        "floor",
        "absolute",
        "power",
        "minimum",
        "maximum",
    ]
    a: str
    b: str = ""


class Prices(Model):
    mode: Literal["crossover", "unit_cost"]
    names: list[str] = Field(min_length=2, max_length=2)
    prices: list[str] = Field(min_length=2, max_length=2)
    quantities: list[str] = Field(min_length=2, max_length=2)
    unit: str
    scale: str = "1"
    currency: str = ""
    strict: bool = True


class Decision(Model):
    path: Literal["compute", "fact", "external", "clarify"]
    prices: Prices | None = None
    steps: list[Step] = Field(default_factory=list, max_length=16)
    answer: str = Field("", max_length=600)
    reference: str = Field("", max_length=180)
    assumption: str = Field("", max_length=250)
    deeper: list[str] = Field(default_factory=list, max_length=3)
    parts: list[str] = Field(default_factory=list, max_length=3)
    proxy: str = Field("", max_length=240)


PROMPT = """Decide what this question NEEDS before any search. No code or arithmetic results.
compute: inputs are given, including hypothetical prices, percentage changes, savings, crossover or scenarios.
For break-even use prices with mode crossover instead of steps: names are alternatives, prices are
fixed fees (zero if none), quantities are recurring costs per unit, unit is plural, strict true for strictly
cheaper. For comparing two unit prices use prices with mode unit_cost: quantities in the same source unit,
prices for the whole packages, scale is source units per requested unit. Currency is a symbol only.
Copy original numbers as strings, never simplify inputs. For both modes omit steps and answer.
Otherwise plan ordered arithmetic steps. Each operand is a numeric string copied from the question (no currency symbol,
commas or percent sign), a conventional constant (0,1,2,7,12,24,60,100,365,1000), or s1, s2 etc referencing
earlier steps numbered from one. Percentages require dividing by 100. Label every step. Put placeholders
{s1}, {s2} etc into a short plain answer, including units, never digits outside placeholders.
For cost comparisons show both totals and saving, use minimum and absolute.  Do not guess which wins, use {winner} for the lower cost when a minimum
step compares two previous total steps labelled with just the two option names.
fact: a stable known fact, meaning or explanation. Answer directly in one or two short plain sentences without Markdown, dates, digits or tangents. Name a specific
reliable reference work and relevant entry in reference, no URLs or invented quotes. Use external if
uncertain, current, numerical observations, records, prices or comparisons need published data.
clarify: only a broken premise, materially ambiguous typo or indispensable missing user number.
State precisely what is missing, offer possible corrections. Otherwise assume the conventional meaning.
external: no answer text. Give proxy as a standalone question for the nearest published measure, preserving
scope. If the requested measure is derived from multiple published quantities, give parts as two or three
independent lookup questions for matching periods and populations, one per input. Plan steps with p1, p2,
p3 for fetched values, s1 etc for results; supply answer template as for compute and explain assumptions.
Use the original period and entity in each part. Request raw counts or percentages, not scaled units.
For all paths give two useful, specific standalone follow-up questions in deeper. Respect corrections
and use prior context only for genuine follow-ups. Never fabricate evidence."""


OPS = {
    "add": operator.add,
    "subtract": operator.sub,
    "multiply": operator.mul,
    "divide": operator.truediv,
    "minimum": min,
    "maximum": max,
}
CONSTANTS = {Decimal(n) for n in (0, 1, 2, 7, 12, 24, 60, 100, 365, 1000)}
NUMBER = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)")


def calculate(plan, question, parts=()):
    allowed = CONSTANTS | {
        Decimal(n.replace(",", "")) for n in NUMBER.findall(question)
    }
    values = {f"p{i}": Decimal(str(v)) for i, v in enumerate(parts, 1)}
    labels, rows = {}, []

    def operand(token):
        token = token.strip("{}")
        if token in values:
            return values[token]
        if not NUMBER.fullmatch(token):
            raise ValueError("Expected a supplied operand")
        value = Decimal(token.replace(",", ""))
        if value not in allowed:
            raise ValueError("Operand not supplied")
        return value

    if plan.prices:
        p = plan.prices
        costs = list(map(operand, p.prices))
        rates = list(map(operand, p.quantities))
        if min(costs + rates) < 0 or any(len(x) > 90 for x in p.names):
            raise ValueError("Use nonnegative costs and quantities")
        if p.mode == "unit_cost":
            scale = operand(p.scale)
            if min(rates) <= 0 or scale <= 0:
                raise ValueError("Positive quantities required")
            amounts = [c * scale / r for c, r in zip(costs, rates)]
            diff = abs(amounts[0] - amounts[1])
            rows = [
                [n, str(c), str(q), str(a)]
                for n, c, q, a in zip(p.names, costs, rates, amounts)
            ]
            winner = p.names[amounts.index(min(amounts))]
            line = (
                f"{winner} costs {p.currency}{diff:,.4f}".rstrip("0").rstrip(".")
                + f" less per {p.unit}."
                if diff
                else "Both cost the same per unit."
            )
            return line, {
                "columns": ["Option", "Price", "Quantity", "Cost per " + p.unit],
                "rows": rows,
            }
        if rates[0] == rates[1]:
            return (
                "Both cost the same at any usage."
                if costs[0] == costs[1]
                else f"{p.names[costs.index(min(costs))]} always costs less."
            ), None
        i = rates.index(min(rates))
        cross = (costs[i] - costs[1 - i]) / (rates[1 - i] - rates[i])
        first = max(0, int(cross.to_integral_value(rounding=ROUND_FLOOR)) + 1)
        line = f"{p.names[i]} costs less from {first} {p.unit}."
        if not p.strict and cross >= 0:
            line = (
                f"Break-even is {cross:,.4f}".rstrip("0").rstrip(".")
                + f" {p.unit}. "
                + line
            )
        rows = [
            [str(n), *[str(c + n * r) for c, r in zip(costs, rates)]]
            for n in sorted({max(0, first - 1), first})
        ]
        return line, {"columns": [p.unit, *p.names], "rows": rows}
    winner = None
    for i, step in enumerate(plan.steps, 1):
        a = operand(step.a)
        op = step.op
        if op in ("ceil", "floor", "absolute"):
            result = (
                abs(a)
                if op == "absolute"
                else a.to_integral_value(
                    rounding=ROUND_CEILING if op == "ceil" else ROUND_FLOOR
                )
            )
        else:
            b = operand(step.b)
            if op == "power":
                if abs(b) > 1000 or b != int(b):
                    raise ValueError("Unsupported exponent")
                result = a ** int(b)
            else:
                result = OPS[op](a, b)
            if op == "minimum" and step.a in labels and step.b in labels:
                winner = (
                    labels[step.a if a < b else step.b]
                    if a != b
                    else "Neither (equal cost)"
                )
        if not result.is_finite() or abs(result) > Decimal("1e40"):
            raise ValueError("Value outside supported range")
        key = f"s{i}"
        labels[key] = step.label
        values[key] = result
        rows.append(
            [key, step.label, " ".join([op, step.a, step.b]).strip(), str(result)]
        )
    template = plan.answer
    if (
        not rows
        or not re.search(r"\{s\d+\}", template)
        or any(
            n not in NUMBER.findall(question)
            for n in NUMBER.findall(re.sub(r"\{[sp]\d+\}", "", template))
        )
    ):
        raise ValueError("Use only step placeholders for results")

    def render(match):
        key = match[1]
        if key == "winner" and winner:
            return winner
        if key not in values:
            raise ValueError("Unknown result")
        v = values[key]
        if match.start() and template[match.start() - 1] in "$€£¥":
            return f"{v:,.2f}"
        return (
            f"{v:,.4f}".rstrip("0").rstrip(".")
            if abs(v) >= Decimal(".0001") or not v
            else f"{v:.4g}"
        )

    line = re.sub(r"\{(\w+)\}", render, template)
    if "{" in line or "}" in line:
        raise ValueError("Invalid placeholder")
    return line, {"columns": ["Step", "Quantity", "Operation", "Value"], "rows": rows}


def offers(plan):
    return [
        {"label": "Explore", "kind": "followup", "question": q[:400]}
        for q in plan.deeper
        if len(q.strip()) >= 3
    ][:3]


def direct(plan, question):
    line, table, source = plan.answer, None, plan.reference
    if plan.path == "compute":
        line, table = calculate(plan, question)
        source = "Your inputs, calculated in Python"
    if not line.strip() or (plan.path == "fact" and not source.strip()):
        raise ValueError("Missing explanation or reference")
    return {
        "status": "answered",
        "kind": plan.path,
        "line": line,
        "table": table,
        "source": {"name": source} if source else None,
        "offers": offers(plan),
        "caveats": [plan.assumption] if plan.assumption else [],
    }


def decide(client, body):
    prior = (body.previous or {}).get("question", "")
    data = {
        "question": body.question,
        "previous": str(prior)[:400],
        "correction": body.correction,
        "today": date.today().isoformat(),
    }
    context = " ".join(str(x or "") for x in (body.question, prior, body.correction))
    for _ in range(2):
        plan = structured(client, Decision, PROMPT, data, 1100)
        if plan.path == "external":
            return plan, None
        try:
            return plan, direct(plan, context)
        except (ValueError, DecimalException) as exc:
            data["repair"] = f"Replan without calculating. {type(exc).__name__}: {exc}"
    return plan, direct(
        Decision(
            path="clarify",
            answer="I couldn’t verify that calculation or source. Can you specify the inputs and units?",
            deeper=plan.deeper,
        ),
        context,
    )
