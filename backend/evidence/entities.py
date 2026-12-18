"""Descriptive comparison of named rows, not a sample or hypothesis test."""
import re
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from .plans import price_value

ENTITY_HEADER = re.compile(r"\b(platform|provider|service|product|brand|model|player|team|country|city|name|company|option|item|plan|meal|dish|device|school|university)\b", re.I)
SEPARATOR = re.compile(r"\s+(?:vs\.?|versus|against|better than|worse than)\s+", re.I)
BILLING = re.compile(r"^(.+?)\s*(?:/|per\s+)(mo(?:nth)?|yr|year|annum)\s*$", re.I)
STOP = set("compare comparison which what is are was were better worse best than the a an and to of for in video streaming service services please between how do does more efficient together".split())


def words(value):
    return set(re.findall(r"[^\W_]+", value.casefold())) - STOP


def choice(side, labels):
    tokens = words(side)
    if not tokens:
        return None
    normalized = " ".join(re.findall(r"[^\W_]+", side.casefold()))
    full = [" ".join(re.findall(r"[^\W_]+", label.casefold())) for label in labels]
    exact = [i for i, label in enumerate(full) if label and re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", normalized)]
    if len(exact) == 1:
        return exact[0]
    scores = [len(tokens & words(label)) for label in labels]
    best = max(scores, default=0)
    return scores.index(best) if best and scores.count(best) == 1 else None


def monthly(value):
    match = BILLING.fullmatch(value.strip())
    if not match:
        return None
    price = price_value(match[1])
    if not price:
        return None
    currency, cents = price
    months = 12 if match[2].lower() in {"yr", "year", "annum"} else 1
    effective = Fraction(cents, months)
    display = (Decimal(effective.numerator) / Decimal(effective.denominator) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"currency": currency, "monthly": str(display), "months": months,
            "minor_numerator": effective.numerator, "minor_denominator": effective.denominator}


def entity_comparison(rows, question):
    # Explicit named entities with one record per entity. Don't infer a
    # comparison between repeated observations, years, or unlabeled groups.
    if len(rows) < 3 or len(rows) > 41 or len(rows[0]) < 2:
        return None
    sides = SEPARATOR.split(question.strip(), maxsplit=1)
    if len(sides) != 2:
        explicit = re.search(r"\b(?:compare|between)\s+(.+?)\s+and\s+(.+)", question, re.I)
        if not explicit:
            return None
        sides = [explicit[1], explicit[2]]
    entity = next((i for i, h in enumerate(rows[0]) if ENTITY_HEADER.search(h)
                   and all(words(row[i]) for row in rows[1:])
                   and len({row[i].strip().casefold() for row in rows[1:]}) == len(rows)-1), None)
    if entity is None:
        return None
    labels = [r[entity] for r in rows[1:]]
    a, b = (choice(side, labels) for side in sides)
    if a is None or b is None or a == b:
        return None
    fields = [{"name": name, "index": i} for i, name in enumerate(rows[0]) if i != entity]
    options = [{"label": r[entity], "values": [{"raw": r[f["index"]], "billing": monthly(r[f["index"]])} for f in fields]}
               for r in rows[1:]]
    return {"entity_header": rows[0][entity], "fields": [f["name"] for f in fields],
            "options": options, "selected": [a, b]}
