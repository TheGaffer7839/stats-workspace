"""Classify before discovery. Only a small, fixed arithmetic vocabulary is executable."""

import operator
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, DecimalException
from typing import Literal

from pydantic import Field

from contract import Model
from sources import _today
from llm.client import structured


class Step(Model):
    label: str = Field(min_length=1, max_length=70)
    op: Literal[
        "add",
        "subtract",
        "multiply",
        "increase_percent",
        "decrease_percent",
        "percent_of",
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


class Tariff(Model):
    name: str = Field(min_length=1, max_length=90)
    fixed_fee: str = Field(description="Paid once even at zero uses, otherwise 0")
    per_use: str = Field(description="Paid for every unit of usage, otherwise 0")


class Crossover(Model):
    options: list[Tariff] = Field(min_length=2, max_length=2)
    unit: str
    strict: bool = True


class Prices(Model):
    names: list[str] = Field(min_length=2, max_length=2)
    prices: list[str] = Field(min_length=2, max_length=2)
    quantities: list[str] = Field(min_length=2, max_length=2)
    unit: str
    scale: str = "1"
    currency: str = ""


class Decision(Model):
    analysis: Literal["relationship","distribution","over time"] | None = None
    path: Literal["compute", "fact", "external", "clarify"]
    prices: Prices | None = None
    crossover: Crossover | None = None
    money: bool = False
    steps: list[Step] = Field(default_factory=list, max_length=16)
    answer: str = Field("", max_length=600)
    reference: str = Field("", max_length=180)
    assumption: str = Field("", max_length=250)
    deeper: list[str] = Field(default_factory=list, max_length=3)
    parts: list[str] = Field(default_factory=list, max_length=3)
    proxy: str = Field("", max_length=240)


PROMPT = """Decide what this question NEEDS before any search. Empirical relationships, association or correlation of two measures ALWAYS use path external and analysis relationship, never fact. A distribution across observations uses path external and analysis distribution. Change in one rate or value through dates uses analysis over time, even if it is a ratio between two entities. Time is never a second measure. For rankings, lookups and comparisons of entities omit analysis. No code or arithmetic results.
compute: inputs are given, including hypothetical prices, percentage changes, savings, crossover or scenarios.
For break-even use crossover instead of steps. Each option has fixed_fee and per_use as strings; a pure per-unit rate has fixed_fee "0". Unit is plural. For strictly cheaper set strict true. Comparing package costs on a common unit MUST use prices, without steps or answer: quantities in the same source unit,
prices for the whole packages, scale is source units per requested unit. Currency is a symbol only.
Copy original numbers as strings, never simplify inputs. For both modes omit steps and answer.
Otherwise plan ordered arithmetic steps. Set money true for monetary results and prefix monetary placeholders with currency symbols. Each operand is a numeric string copied from the question (no currency symbol,
commas or percent sign), a conventional constant (0,1,2,7,12,24,60,100,365,1000), or s1, s2 etc referencing
earlier steps numbered from one. For tax or markup use increase_percent(a=base,b=original percentage). For discount use decrease_percent the same way. percent_of computes a times b percent. Do not convert b to a decimal. Label every step. Put placeholders
{s1}, {s2} etc into a short plain answer, including units, never digits outside placeholders.
For cost comparisons show both totals and saving, use minimum and absolute.  Do not guess which wins, use {winner} for the lower cost when a minimum
step compares two previous total steps labelled with just the two option names.
fact: a stable known fact, meaning or explanation. Answer directly in one or two short plain sentences without Markdown, dates, digits or tangents. Name one widely known reliable reference work and subject heading in reference. No author lists, article titles, years, page numbers, links or invented quotations. Use external if
uncertain, current, numerical observations, records, prices or comparisons need published data.
clarify: only a broken premise, materially ambiguous typo or indispensable missing user number.
State precisely what is missing, offer possible corrections. Otherwise assume the conventional meaning.
external: no answer text. Give proxy as a standalone question for the nearest published measure, preserving
scope. Leave parts and steps empty for direct observations, published indicators and comparisons. Only if the requested measure must be constructed from multiple published quantities, give parts as two or three
independent lookup questions for matching periods and populations, one per input. Plan steps with p1, p2,
p3 for fetched values, s1 etc for results; supply answer template as for compute and explain assumptions.
Use the original period and entity in each part. If the user asks for a count from a share, multiply the base by the share and divide by 100. Never substitute a percentage for the count. Request raw counts or percentages, not scaled units.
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


SMALL = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ],
        range(21),
        strict=True,
    )
)


def numeric_text(question):
    return re.sub(
        r"\b[a-z]+\b",
        lambda m: str(SMALL.get(m[0].lower(), m[0])),
        question,
        flags=re.IGNORECASE,
    )


def calculate(plan, question, parts=()):
    question = numeric_text(question)
    allowed = CONSTANTS | {
        Decimal(n.replace(",", "")) for n in NUMBER.findall(question)
    }
    values = {f"p{i}": Decimal(str(v)) for i, v in enumerate(parts, 1)}
    labels, rows = {}, []

    def operand(token):
        token = numeric_text(token.strip("{}"))
        if token in values:
            return values[token]
        if not NUMBER.fullmatch(token):
            raise ValueError("Expected a supplied operand")
        value = Decimal(token.replace(",", ""))
        if value not in allowed:
            raise ValueError("Operand not supplied")
        return value

    if plan.prices and plan.crossover:
        raise ValueError("Choose one pricing model")
    if plan.prices or plan.crossover:
        if plan.prices:
            p = plan.prices
            costs = list(map(operand, p.prices))
            rates = list(map(operand, p.quantities))
            if min(costs) < 0:
                raise ValueError("Use nonnegative costs")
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
        c = plan.crossover
        names = [o.name for o in c.options]
        costs = [operand(o.fixed_fee) for o in c.options]
        rates = [operand(o.per_use) for o in c.options]
        if min(costs + rates) < 0:
            raise ValueError("Use nonnegative costs")
        if rates[0] == rates[1]:
            return (
                "Both cost the same at any usage."
                if costs[0] == costs[1]
                else f"{names[costs.index(min(costs))]} always costs less."
            ), None
        i = rates.index(min(rates))
        cross = (costs[i] - costs[1 - i]) / (rates[1 - i] - rates[i])
        first = max(0, int(cross.to_integral_value(rounding=ROUND_FLOOR)) + 1)
        line = f"{names[i]} costs less from {first} {c.unit}."
        if not c.strict and cross >= 0:
            line = (
                f"Break-even is {cross:,.4f}".rstrip("0").rstrip(".")
                + f" {c.unit}. "
                + line
            )
        rows = [
            [str(n), *[str(c + n * r) for c, r in zip(costs, rates)]]
            for n in sorted({max(0, first - 1), first})
        ]
        return line, {"columns": [c.unit, *names], "rows": rows}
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
            if op in ("increase_percent", "decrease_percent", "percent_of"):
                portion = a * b / 100
                result = {
                    "increase_percent": a + portion,
                    "decrease_percent": a - portion,
                    "percent_of": portion,
                }[op]
            elif op == "power":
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
        rows.append([key, step.label, f"{op} {step.a} {step.b}".strip(), str(result)])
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
        if (match.start() and template[match.start() - 1] in "$€£¥") or (
            plan.money
            and key == f"s{len(plan.steps)}"
            and not template[match.end() :].lstrip().startswith("%")
        ):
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
    ][:3] or [
        {
            "label": "Explain",
            "kind": "followup",
            "question": "How does that work, step by step?",
        },
        {
            "label": "Explore",
            "kind": "followup",
            "question": "Which assumptions matter most here?",
        },
    ]


def direct(plan, question):
    line, table, source = plan.answer, None, plan.reference
    if plan.path == "compute":
        line, table = calculate(plan, question)
        source = "Your inputs, calculated in Python"
    if plan.path == "fact" and re.search(r"\d", line):
        raise ValueError("Use a brief qualitative explanation without numerical claims")
    if not line.strip() or (plan.path == "fact" and not source.strip()):
        raise ValueError("Missing explanation or reference")
    return {
        "status": "answered",
        "kind": plan.path,
        "line": line,
        "table": table,
        "source": {
            "name": ("Suggested reference · " if plan.path == "fact" else "") + source
        }
        if source
        else None,
        "offers": offers(plan),
        "caveats": [plan.assumption] if plan.assumption else [],
    }


def decide(client, body):
    prior = (body.previous or {}).get("question", "")
    data = {
        "question": body.question,
        "supplied_numbers": NUMBER.findall(numeric_text(body.question)),
        "previous": str(prior)[:400],
        "correction": body.correction,
        "today": _today().isoformat(),
    }
    context = " ".join(str(x or "") for x in (body.question, prior, body.correction))
    for _ in range(2):
        plan = structured(client, Decision, PROMPT, data, 1100)
        if plan.analysis:
            return plan.model_copy(update={"path":"external"}), None
        if plan.path == "fact" and (
            not plan.reference.strip() or re.search(r"\d", plan.answer)
        ):
            # A numeric assertion or a reference-free recollection needs evidence.
            return plan.model_copy(update={"path": "external", "answer": ""}), None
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
