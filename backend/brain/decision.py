"""Classify before discovery. Only a small, fixed arithmetic vocabulary is executable."""

from brain.timing import timed
import operator
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, DecimalException
from typing import Literal

from pydantic import Field, model_validator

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


class Finance(Model):
    kind: Literal["loan_payment", "savings", "growth"] = Field(
        description="loan_payment: repayment per period on a loan. savings: balance after regular deposits "
        "(plus an optional starting sum). growth: a single sum compounding over time"
    )
    amount: str = Field(description="Loan principal, the regular deposit, or the starting sum")
    rate: str = Field(description="Annual interest or growth rate in percent, as written")
    years: str
    per_year: str = Field("12", description="Payments or compounding periods per year")
    start: str = Field("0", description="savings only: starting balance, otherwise 0")
    currency: str = ""


class Decision(Model):
    path: Literal["compute", "fact", "external", "clarify"]
    finance: Finance | None = None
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

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for k, limit in (("answer", 600), ("reference", 180), ("assumption", 250), ("proxy", 240)):
            if k in out:
                if out[k] is None:
                    out[k] = ""
                elif isinstance(out[k], str) and len(out[k]) > limit:
                    out[k] = out[k][:limit].rstrip()
        for k, limit in (("steps", 16), ("deeper", 3), ("parts", 3)):
            if isinstance(out.get(k), list) and len(out[k]) > limit:
                out[k] = out[k][:limit]
        return out


_DEFINITION_ASK = re.compile(r"^\s*(?:what\s+(?:is|are|does)|define|meaning\s+of|explain\s+(?:what|how|why)|how\s+does\s+.+\s+work)\b", re.I)
_EMPIRICAL_CLAIM = re.compile(
    r"\b(?:more|less|fewer|faster|slower|higher|lower|better|worse|worst|best|longer|shorter|hotter|colder|"
    r"richer|poorer|happier|bigger|smaller|fading|rising|falling|growing|declining|increasing|decreasing|"
    r"shrinking|recover(?:ed|ing)?|protect(?:s|ing)?|holds?\s+its\s+value|taking\s+over|twice|double|half|"
    r"crash(?:es|ing)?|vs\.?|versus|compared|than|always|never|true\s+or\s+false)\b",
    re.I,
)


PROMPT = """Decide what this question NEEDS before any search. No code or arithmetic results.
compute: inputs are given, including hypothetical prices, percentage changes, savings, crossover or scenarios.
For break-even use crossover instead of steps. Each option has fixed_fee and per_use as strings; a pure per-unit rate has fixed_fee "0". Unit is plural. For strictly cheaper set strict true. Comparing package costs on a common unit MUST use prices, without steps or answer: quantities in the same source unit,
prices for the whole packages, scale is source units per requested unit. Currency is a symbol only.
Copy original numbers as strings, never simplify inputs. For both modes omit steps and answer.
Loan repayments, savings with regular deposits, and a sum growing at a rate MUST use finance (loan_payment, savings or growth), without steps or answer: amount, annual rate in percent, years, per_year (12 for loans and savings, 1 for growth, unless the question states otherwise), start for an initial savings balance. Python applies the standard formula.
Otherwise plan ordered arithmetic steps. Set money true for monetary results and prefix monetary placeholders with currency symbols. Each operand is a numeric string copied from the question (no currency symbol,
commas or percent sign), a conventional constant (0,1,2,7,12,24,60,100,365,1000), or s1, s2 etc referencing
earlier steps numbered from one. For tax or markup use increase_percent(a=base,b=original percentage). For discount use decrease_percent the same way. percent_of computes a times b percent. Do not convert b to a decimal. Label every step. Put placeholders
{s1}, {s2} etc into a short plain answer, including units, never digits outside placeholders.
For cost comparisons show both totals and saving, use minimum and absolute.  Do not guess which wins, use {winner} for the lower cost when a minimum
step compares two previous total steps labelled with just the two option names.
fact: ONLY a timeless definition, concept, or how-it-works explanation (never an empirical claim, trend, comparison, or real-world assertion about whether something is rising, falling, faster, better, hotter, rarer, or protects value). Answer directly in one or two short plain sentences without Markdown, dates, digits or tangents. Name one widely known reliable reference work and subject heading in reference. No author lists, article titles, years, page numbers, links or invented quotations. Use external for ANY empirical claim, trend, comparison, price, record, or real-world observation that should be verified with published data.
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


def _money(v, cur):
    return f"{cur}{v:,.2f}"


def _finance(f, operand):
    """Standard loan / savings / growth formulas in Decimal. Inputs must come from the question."""
    amount, rate, years = operand(f.amount), operand(f.rate), operand(f.years)
    per = Decimal(f.per_year.strip() or "12")
    if per not in {Decimal(n) for n in (1, 2, 4, 12, 26, 52, 365)}:
        per = operand(f.per_year)
    start = operand(f.start) if f.start.strip() not in ("", "0") else Decimal(0)
    if amount < 0 or rate < 0 or years <= 0 or years > 100 or per <= 0:
        raise ValueError("Finance inputs must be positive")
    n = int((years * per).to_integral_value())
    r = rate / 100 / per
    g = (1 + r) ** n
    cur = f.currency.strip()[:3]
    rows = []
    if f.kind == "loan_payment":
        pay = amount / n if r == 0 else amount * r * g / (g - 1)
        total = pay * n
        bal = amount
        rows.append(["0", f"{amount:.2f}"])
        for k in range(1, n + 1):
            interest = bal * r
            bal = bal + interest - pay
            if k % int(per) == 0 or k == n:
                rows.append([str(k // int(per) if k % int(per) == 0 else k), f"{max(bal, Decimal(0)):.2f}"])
        line = (f"Your payment is {_money(pay, cur)} per period ({n} payments), "
                f"{_money(total, cur)} in total, of which {_money(total - amount, cur)} is interest.")
        if per == 12:
            line = line.replace("per period", "a month")
        return line, {"columns": ["Year", "Balance left"], "rows": rows}
    if f.kind == "savings":
        bal, paid = start, start
        rows.append(["0", f"{paid:.2f}", f"{bal:.2f}"])
        for k in range(1, n + 1):
            bal = bal * (1 + r) + amount
            paid += amount
            if k % int(per) == 0 or k == n:
                rows.append([str(k // int(per) if k % int(per) == 0 else k), f"{paid:.2f}", f"{bal:.2f}"])
        span = format(years.normalize(), "f")
        line = (f"After {span} {'year' if years == 1 else 'years'} you would have {_money(bal, cur)}: {_money(paid, cur)} paid in "
                f"and {_money(bal - paid, cur)} earned in interest.")
        return line, {"columns": ["Year", "Paid in", "Balance"], "rows": rows}
    bal = amount
    rows.append(["0", f"{bal:.2f}"])
    for k in range(1, n + 1):
        bal = bal * (1 + r)
        if k % int(per) == 0 or k == n:
            rows.append([str(k // int(per) if k % int(per) == 0 else k), f"{bal:.2f}"])
    span = format(years.normalize(), "f")
    line = (f"{_money(amount, cur)} growing at {rate:f}% a year becomes {_money(bal, cur)} after "
            f"{span} {'year' if years == 1 else 'years'}, a gain of {_money(bal - amount, cur)}.")
    return line, {"columns": ["Year", "Value"], "rows": rows}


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

    if plan.finance:
        return _finance(plan.finance, operand)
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
    final = values.get(f"s{len(rows)}")
    supplied = [Decimal(n.replace(",", "")) for n in NUMBER.findall(question)]
    signed_steps = set()
    for i, step in enumerate(plan.steps, 1):
        operands = [step.a] if step.op in ("ceil", "floor", "absolute") else [step.a, step.b]
        if step.op == "subtract" or any(
            numeric_text(token.strip("{}")) in signed_steps for token in operands
        ):
            signed_steps.add(f"s{i}")
    signed = f"s{len(rows)}" in signed_steps
    if final is not None and supplied and min(supplied) >= 0 and not signed:
        # Without a subtraction feeding this result, positive inputs cannot give a negative or
        # vanishing result in an everyday sum: a step used the wrong earlier result
        # (e.g. the rate alone where 1 + rate was needed). An explicit difference may
        # legitimately be zero or signed in either direction.
        if final < 0 or (final != 0 and abs(final) < Decimal("1e-6")):
            raise ValueError(
                f"Implausible result {final:.4g} from positive inputs; check every step uses the right "
                "earlier result, e.g. add 1 to a periodic rate before raising it to a power"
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


@timed("decide")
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
    for _ in range(3):
        plan = structured(client, Decision, PROMPT, data, 1100)
        asked = body.question.strip()
        claim = not asked.endswith("?") and not re.match(
            r"(?i)(explain|define|describe|what|how|why|who|when|where|which|tell|list|show|give|is|are|does|do|can)\b", asked)
        if plan.path == "fact" and (
            not plan.reference.strip()
            or re.search(r"\d", plan.answer)
            or claim
            or (_EMPIRICAL_CLAIM.search(body.question) and not _DEFINITION_ASK.search(body.question))
        ):
            # A claim, numeric assertion, empirical claim, or reference-free recollection needs real data.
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
