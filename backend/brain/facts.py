"""FLOW step 3: what the answer needs, as facts (thing + measure + period + unit), never a table layout."""
from __future__ import annotations


def facts(item) -> list[dict]:
    if item is None:
        return []
    out = []
    for f in getattr(item, "facts", None) or []:
        if f.measure.strip():
            out.append({"thing": f.thing.strip(), "measure": f.measure.strip(),
                        "period": f.period.strip() or (item.time.chosen or ""), "unit": f.unit.strip() or (item.unit or "")})
    if not out:
        things = [e.name for e in item.entities if e.named and e.status != "nonexistent"] or \
                 [e.name for e in item.entities if e.status != "nonexistent"][:1]
        measure = item.measure or item.restatement
        for thing in things[:4] or [""]:
            out.append({"thing": thing, "measure": measure, "period": item.time.chosen or "", "unit": item.unit or ""})
    seen, unique = set(), []
    for f in out:
        key = identity(f)
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique[:6]


def identity(f: dict) -> tuple[str, ...]:
    return tuple(" ".join(f.get(k, "").casefold().split()) for k in ("thing", "measure", "period", "unit"))


def describe(f: dict) -> str:
    text = " ".join(x for x in (f["thing"], f["measure"]) if x)
    return text + (f" ({f['unit']})" if f.get("unit") and f["unit"].lower() not in text.lower() else "")


def summary(fs: list[dict]) -> str:
    periods = list(dict.fromkeys(f["period"] for f in fs if f["period"]))
    text = "; ".join(describe(f) for f in fs)
    if len(periods) <= 1:
        return text + (f" · {periods[0]}" if periods else "")
    return "; ".join(describe(f) + (f" · {f['period']}" if f["period"] else "") for f in fs)
