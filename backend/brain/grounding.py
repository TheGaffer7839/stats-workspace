"""Conservative evidence compatibility checks, independent of the presenting model.

These are guards, not a semantic fact verifier. Unclear measurements should
remain partial rather than acquire an invented unit or comparison.
"""
from __future__ import annotations

import re
from .tables import number_of, range_of

_ALIASES = {
    "population": "population", "pop": "population", "people": "population", "inhabitants": "population",
    "cost": "price", "costs": "price", "pricing": "price", "prices": "price",
    "tall": "height", "elevation": "height", "long": "length", "longer": "length",
    "weight": "mass", "weighs": "mass", "seats": "seat", "attendance": "attendance",
}
_STOP = set("a an the of in for each all total number no count value figure by per and or is are was were has have had how much many tv television series show shows company companies organization organizations country countries city cities team teams".split())


def terms(text: str) -> set[str]:
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return {_ALIASES.get(w, w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
            for w in words if w not in _STOP}


def measure_matches(measure: str, context: str, thing: str = "") -> bool:
    wanted = terms(measure) - terms(thing)
    return bool(wanted) and wanted <= terms(context)


_GROUPS = {
    "m": ("m", "meter", "meters", "metre", "metres"),
    "km": ("km", "kilometer", "kilometers", "kilometre", "kilometres"),
    "ft": ("ft", "foot", "feet"),
    "mi": ("mi", "mile", "miles"),
    "in": ("inch", "inches"),
    "kg": ("kg", "kilogram", "kilograms"),
    "g": ("g", "gram", "grams"),
    "t": ("tonne", "tonnes", "metric ton", "metric tons"),
    "lb": ("lb", "lbs", "pound", "pounds"),
    "%": ("%", "percent", "per cent", "percentage", "pct", "% of total"),
    "USD": ("US$", "USD", "US dollars", "US dollar"),
    "EUR": ("€", "EUR", "euro", "euros"),
    "GBP": ("£", "GBP", "pounds sterling"),
    "INR": ("₹", "INR", "rupee", "rupees"),
    "$": ("$", "dollar", "dollars"),
    "people": ("people", "persons", "inhabitants"),
}
_UNIT = {alias.casefold(): canonical for canonical, aliases in _GROUPS.items() for alias in aliases}
_NUMBER_UNIT = re.compile(r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?(?:\s+(?:million|billion|trillion|thousand))?)\s*(" +
                          "|".join(re.escape(a) for a in sorted(_UNIT, key=len, reverse=True)) + r")(?!\w)", re.I)


def canonical_unit(unit: str) -> str:
    unit = " ".join((unit or "").split())
    return _UNIT.get(unit.casefold(), unit.casefold())


_PREFIX = re.compile(r"(US\$|[$€£₹])\s*-?\d", re.I)


def stated_units(value: str) -> set[str]:
    return {canonical_unit(m[2]) for m in _NUMBER_UNIT.finditer(value)} | {canonical_unit(m[1]) for m in _PREFIX.finditer(value)}


def value_context(quote: str, value: str) -> str:
    """Only use a clause containing the literal to support its measurement."""
    clauses = re.split(r";|[\n]|(?<=[.!?])\s+(?=[A-Z])", quote)
    matches = [c for c in clauses if re.search(r"(?<![\w.])" + re.escape(value) + r"(?![\w]|[.,]\d)", c, re.I)]
    return " ".join(matches) if matches else quote


def adjacent_units(quote: str, value: str) -> set[str]:
    matches = list(_NUMBER_UNIT.finditer(quote))
    return {canonical_unit(m[2]) for m in matches if m[1].strip() == value.strip()}



def numeric_value(value: str, unit: str) -> float | None:
    """Do not label the first number in a dual-unit expression as the second unit."""
    unit = canonical_unit(unit)
    matches = [(number_of(m[1]), canonical_unit(m[2])) for m in _NUMBER_UNIT.finditer(value)]
    if matches and unit in _GROUPS:
        selected = [v for v, u in matches if u == unit]
        if len(selected) == 1:
            return selected[0]
        return None
    embedded = stated_units(value)
    if len(embedded) > 1 or (unit in _GROUPS and embedded and unit not in embedded):
        return None
    return number_of(value)


def period_matches(period: str, date: str, quote: str) -> bool:
    years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", period))
    if not years:
        return True
    dated = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", date))
    observed = dated or set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", quote))
    if len(years) == 1:
        return observed == years
    # Explicit spans: allow a reading within the period, not a reading outside it.
    if len(observed) == 1:
        return min(years) <= next(iter(observed)) <= max(years)
    return bool(observed) and observed <= years
