"""Descriptive comparisons of two groups with counts split by period."""
import re
from fractions import Fraction


def compare_rates(table):
    rows = table.get("rows", [])
    if not table.get("simple") or len(rows) < 3:
        raise ValueError("Choose a rectangular table with comparable counts.")
    if len(rows[0]) == 5 and not any(re.fullmatch(r"[0-9]{4}", h) for h in rows[0][1:]):
        return compare_segment_columns(rows)
    if len(rows) != 3:
        raise ValueError("Choose a rectangular table with a header and two groups.")
    header, *groups = rows
    names = [row[0].strip() for row in groups]
    if not all(names) or names[0] == names[1]:
        raise ValueError("Two distinct group names are required.")
    periods = []
    totals = [[0, 0], [0, 0]]
    for col, label in enumerate(header[1:], 1):
        if not re.fullmatch(r'[0-9]{4}', label):
            continue
        if any(p["label"] == label for p in periods):
            raise ValueError("Duplicate period.")
        counts = []
        for index, row in enumerate(groups):
            match = re.fullmatch(r'([0-9]{1,12})\s*/\s*([0-9]{1,12})', row[col])
            if not match:
                raise ValueError("Expected successes / attempts for each period.")
            n, d = map(int, match.groups())
            if not 0 <= n <= d or d == 0:
                raise ValueError("Invalid counts.")
            totals[index][0] += n
            totals[index][1] += d
            counts.append([n, d])
        periods.append({"label": label, "counts": counts})
    if len(periods) < 2:
        raise ValueError("Need at least two years of comparable counts.")
    for col, label in enumerate(header):
        if label.lower() in ("combined", "total"):
            for row, (n, d) in zip(groups, totals):
                if row[col].replace(" ", "") != f"{n}/{d}":
                    raise ValueError("Reported totals disagree with period counts.")
    return summarize(names, periods, totals, "Year", "Share of successful attempts")


def summarize(names, periods, totals, segment_label, metric):
    pooled = [Fraction(*pair) for pair in totals]
    equal = [sum(Fraction(*p["counts"][i]) for p in periods) / len(periods) for i in range(2)]
    gap = pooled[0] - pooled[1]
    adjusted = equal[0] - equal[1]
    crossing = float(gap / (gap - adjusted)) if gap * adjusted < 0 else None
    return {"groups": names, "periods": periods, "totals": totals,
            "pooled": list(map(float, pooled)), "equal": list(map(float, equal)),
            "crossing": crossing, "segment_label": segment_label, "metric": metric}


def compare_segment_columns(rows):
    """A segment row followed by success/failure counts for two named groups.

    Explicit outcome headers are required. Never infer successes from column position.
    """
    header, *body = rows
    outcome_pairs = {"on time": "late", "success": "failure", "successes": "failures",
                     "converted": "not converted", "wins": "losses"}
    parsed = []
    for label in header[1:]:
        fields = re.split(r"\s+[-–—]\s+", label.strip(), maxsplit=1)
        if len(fields) != 2 or not fields[0]:
            raise ValueError("Expected group - outcome headers.")
        parsed.append((fields[0], fields[1].lower()))
    names = list(dict.fromkeys(g for g, _ in parsed))
    if len(names) != 2 or len(set(parsed)) != 4:
        raise ValueError("Expected exactly two groups with two outcomes each.")
    selections = []
    success = None
    for group in names:
        outcomes = {outcome: i+1 for i,(g,outcome) in enumerate(parsed) if g == group}
        match = [o for o in outcome_pairs if set(outcomes) == {o, outcome_pairs[o]}]
        if len(match) != 1 or (success is not None and match[0] != success):
            raise ValueError("Outcome pairs must match across groups.")
        success = match[0]
        selections.append((outcomes[success], outcomes[outcome_pairs[success]]))
    totals = [[0, 0], [0, 0]]
    periods, reported = [], None
    seen = set()
    for row in body:
        label = row[0].strip()
        if not label or label.casefold() in seen:
            raise ValueError("Missing or duplicate segment.")
        seen.add(label.casefold())
        counts = []
        for a,b in selections:
            values = [row[a], row[b]]
            if any(not re.fullmatch(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})", v.strip()) for v in values):
                raise ValueError("Expected nonnegative integer outcome counts.")
            n, fail = [int(v.replace(",", "")) for v in values]
            if n + fail == 0:
                raise ValueError("No attempts in segment.")
            counts.append([n, n+fail])
        if label.casefold() in {"total", "combined", "overall"}:
            if reported is not None:
                raise ValueError("Duplicate subtotal.")
            reported = counts
            continue
        periods.append({"label": label, "counts": counts})
        for i,(n,d) in enumerate(counts):
            totals[i][0] += n
            totals[i][1] += d
    if len(periods) < 2 or (reported is not None and reported != totals):
        raise ValueError("Not enough segments or totals disagree.")
    metric = {"on time": "On-time arrival rate", "converted": "Conversion rate", "wins": "Win rate"}.get(success, "Success rate")
    return summarize(names, periods, totals, header[0].strip() or "Segment", metric)
