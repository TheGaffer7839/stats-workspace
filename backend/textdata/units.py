"""Deterministic reading of quantities typed in plain text.

The model only copies cells out of the user's text. Every number here comes
from parsing those verbatim cells. Anything that cannot be read without
guessing is returned as a flag, never as a value.
"""

import difflib
import re
from dataclasses import dataclass

TIME = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60, "mn": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
}
TIME_LABEL = {1: "s", 60: "min", 3600: "h"}
ZERO = {"nothing", "none", "zero", "nil", "no", "nope", "never", "nada"}
WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
FILLER = {"and", "about", "around", "approx", "approximately", "roughly", "of",
          "maybe", "like", "just", "only", "almost", "nearly", "~", "for"}
APPROX = {"about", "around", "approx", "approximately", "roughly", "maybe",
          "like", "almost", "nearly", "~"}
CURRENCY = {"$": "$", "€": "€", "£": "£"}
TOKEN = re.compile(r"\d+(?:[.,]\d+)?|[a-zµ]+|[%$€£:~]")


@dataclass
class Reading:
    """One cell. kind: zero | time | plain | unit | flag."""

    kind: str
    value: float | None = None  # seconds for time, the number otherwise
    unit: str | None = None
    note: str | None = None
    reason: str | None = None


def number(tok):
    if re.fullmatch(r"\d+,\d{3}", tok):
        return None  # 1,500: thousands or decimal comma? Do not guess.
    try:
        return float(tok.replace(",", "."))
    except ValueError:
        return WORDS.get(tok)


def typo_of(word):
    known = list(TIME) + ["percent", "kg", "km", "miles"]
    match = difflib.get_close_matches(word, known, n=1, cutoff=0.75)
    return match[0] if match and len(word) > 2 else None


def read(raw):
    """Parse one verbatim cell into a Reading."""
    if raw is None:
        return Reading("flag", reason="empty")
    text = raw.strip().lower()
    if not text:
        return Reading("flag", reason="empty")
    if text in ZERO or text in {"0", "zero minutes", "no time"}:
        return Reading("zero", 0.0)
    if re.search(r"\d+:\d+", text):
        return Reading("flag", reason=f"'{raw}' could be hours:minutes or minutes:seconds")
    if re.search(r"\d+,\d{3}\b", text):
        return Reading("flag", reason=f"'{raw}': the comma could be a thousands separator or a decimal")
    toks = TOKEN.findall(text)
    approx = any(t in APPROX for t in toks)
    toks = [t for t in toks if t not in FILLER]
    pairs = []  # (number, unit or None)
    currency = None
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in CURRENCY:
            currency = CURRENCY[t]
            i += 1
            continue
        n = number(t)
        if t in ("a", "an") and i + 1 < len(toks) and toks[i + 1] in TIME:
            n = 1.0
        if t in ("a", "an") and i + 1 < len(toks) and toks[i + 1] == "half":
            i += 1
            continue
        if t == "half":
            if pairs and pairs[-1][1] in TIME:
                pairs.append((0.5 * TIME[pairs[-1][1]], "s"))
                i += 1
                continue
            if pairs and pairs[-1][1] is None:
                n = pairs.pop()[0] + 0.5  # "two and a half hours"
            else:
                n = 0.5
                if i + 1 < len(toks) and toks[i + 1] in ("a", "an"):
                    i += 1
        if n is None:
            hint = typo_of(t)
            if hint:
                return Reading("flag", reason=f"unknown unit '{t}' (did you mean '{hint}'?)")
            return Reading("flag", reason=f"could not read '{t}' in '{raw}'")
        # Number words add up: "twenty five".
        while i + 1 < len(toks) and toks[i + 1] in WORDS and t in WORDS:
            i += 1
            n += WORDS[toks[i]]
        unit = None
        if i + 1 < len(toks) and number(toks[i + 1]) is None and toks[i + 1] not in ("half", "a", "an"):
            unit = toks[i + 1]
            i += 1
        pairs.append((n, unit))
        i += 1
        if i < len(toks) and toks[i] in CURRENCY:
            currency = CURRENCY[toks[i]]
            i += 1
    if not pairs:
        return Reading("flag", reason=f"no number in '{raw}'")
    notes = []
    if approx:
        notes.append("approximate wording; value taken as written")
    if re.search(r"\d,\d", text):
        notes.append("decimal comma read as a decimal point")
    note = "; ".join(notes) or None
    if any(u in TIME for _, u in pairs):
        seconds = 0.0
        previous = None
        for n, u in pairs:
            if u is None:
                # "1h30": a bare number after a unit means the next smaller unit.
                if previous in (3600, 60):
                    scale = 60 if previous == 3600 else 1
                else:
                    return Reading("flag", reason=f"'{raw}' mixes a duration with a number that has no unit")
            elif u in TIME:
                scale = TIME[u]
            else:
                return Reading("flag", reason=f"'{raw}' mixes time with '{u}'")
            seconds += n * scale
            previous = scale
        return Reading("time", seconds, note=note)
    if len(pairs) > 1:
        return Reading("flag", reason=f"'{raw}' contains several numbers")
    n, u = pairs[0]
    if currency:
        return Reading("unit", n, currency, note)
    if u is None:
        return Reading("plain", n, note=note)
    if u in ("%", "percent", "pct"):
        return Reading("unit", n, "%", note)
    hint = typo_of(u)
    if hint and hint in TIME:
        return Reading("flag", reason=f"unknown unit '{u}' (did you mean '{hint}'?)")
    return Reading("unit", n, u, note)


def fmt(x):
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def resolve(cells):
    """Read a whole quantity column.

    Returns (values, unit, conversions, issues) with one value per cell.
    Values that cannot be read without guessing are None plus an issue.
    """
    readings = [read(c) for c in cells]
    values = [None] * len(cells)
    conversions, issues = [], []
    times = [r for r in readings if r.kind == "time"]
    units = [r.unit for r in readings if r.kind == "unit"]
    if times:
        secs = [r.value for r in times]
        scale = 3600 if all(s % 3600 == 0 for s in secs) else 60 if all(s % 60 == 0 for s in secs) else 1
        unit = TIME_LABEL[scale]
    elif units:
        top = max(set(units), key=units.count)
        unit = top if units.count(top) * 2 > len(units) else None
    else:
        unit = None
    for i, (raw, r) in enumerate(zip(cells, readings)):
        if r.kind == "flag":
            if r.reason != "empty":
                issues.append({"row": i, "raw": raw, "reason": r.reason})
            else:
                issues.append({"row": i, "raw": raw, "reason": "no value given; left missing"})
            continue
        if r.kind == "zero":
            values[i] = 0.0
        elif r.kind == "time":
            if not times:
                continue
            values[i] = r.value / scale
        elif times:
            issues.append({"row": i, "raw": raw, "reason": f"'{raw}' has no time unit while the column holds durations; not guessed"})
            continue
        elif r.kind == "unit":
            if r.unit != unit:
                issues.append({"row": i, "raw": raw, "reason": f"unit '{r.unit}' differs from the column's other values; not converted"})
                continue
            values[i] = r.value
        else:  # plain
            if unit is not None:
                issues.append({"row": i, "raw": raw, "reason": f"'{raw}' has no unit while other values use '{unit}'; not guessed"})
                continue
            values[i] = r.value
        shown = fmt(values[i]) + (f" {unit}" if unit else "")
        if raw.strip().lower() != shown.lower():
            conversions.append({"row": i, "raw": raw.strip(), "value": values[i], "unit": unit,
                                "text": f"{raw.strip()} → {shown}"})
        if r.note:
            issues.append({"row": i, "raw": raw, "reason": r.note})
    return values, unit, conversions, issues


def to_unit(seconds_or_value, unit):
    """Convert a parsed threshold Reading to a column unit, or None."""
    r = seconds_or_value
    if r.kind == "zero":
        return 0.0
    if r.kind == "time":
        scale = {v: k for k, v in TIME_LABEL.items()}.get(unit)
        return r.value / scale if scale else None
    if r.kind == "plain":
        return r.value if unit is None else None  # unitless: do not guess
    if r.kind == "unit" and r.unit == unit:
        return r.value
    return None


THRESHOLD = re.compile(
    r"\b(more than|over|above|longer than|greater than|at least|exceed(?:s|ing)?|"
    r"less than|under|below|shorter than|fewer than|at most)\s+"
    r"([a-z0-9.,]+(?:\s+[a-z0-9.,]+){0,4})"
)
BELOW = ("less", "under", "below", "shorter", "fewer", "at most")


def threshold_from_question(question, unit):
    """Find 'more than five hours' in a question and express it in `unit`.

    Returns (value, direction, phrase) or None. Tries the longest readable
    phrase first so 'five hours tomorrow' still reads 'five hours'.
    """
    for m in THRESHOLD.finditer(question.lower()):
        words = m.group(2).split()
        for k in range(len(words), 0, -1):
            phrase = " ".join(words[:k])
            r = read(phrase)
            if r.kind == "flag":
                continue
            value = to_unit(r, unit)
            if value is None:
                continue
            direction = "below" if m.group(1).startswith(BELOW) else "above"
            return value, direction, f"{m.group(1)} {phrase}"
    return None
