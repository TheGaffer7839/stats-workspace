"""Extract explicit same-tier subscription terms and prices from source tables."""
import re

TERM = re.compile(r"^(\d{1,2})[\s-]*months?\s*(?:\(([^)]+)\))?$", re.I)
PRICE = re.compile(r"^\$\s*(\d{1,5})(?:\.(\d{2}))?\s+USD$", re.I)
US_PRICE = re.compile(r"^\$\s*(\d{1,5})(?:\.(\d{2}))?(?:\s+USD)?$", re.I)


def compare_plans(table):
    rows = table.get("rows", [])
    if table.get("nested") or len(rows) < 2 or not rows[0]:
        return []
    if rows[0][0].strip().casefold() not in {"country", "region", "market"}:
        return compare_term_rows(table)
    if 0 in table.get("complex_rows", []):
        return []
    terms = {}
    for i, label in enumerate(rows[0][1:], 1):
        match = TERM.fullmatch(label.strip())
        if match:
            months = int(match[1])
            if 1 <= months <= 24:
                tier = (match[2] or "Standard").strip()
                terms.setdefault(tier, []).append((i, months))
    result = []
    for ri, row in enumerate(rows[1:], 1):
        if ri in table.get("complex_rows", []) or len(row) != len(rows[0]) or not row[0].strip():
            continue
        for tier, columns in terms.items():
            if len(columns) < 2 or len({m for _, m in columns}) != len(columns):
                continue
            plans = []
            for i, months in columns:
                match = PRICE.fullmatch(row[i].strip())
                if not match:
                    break
                cents = int(match[1]) * 100 + int(match[2] or "0")
                if cents <= 0:
                    break
                plans.append({"months": months, "cents": cents, "source_label": rows[0][i]})
            else:
                result.append({"region": row[0], "tier": tier, "currency": "USD", 
                               "plans": sorted(plans, key=lambda p: p["months"])})
    return result


def compare_term_rows(table):
    """Handle explicitly US-priced tables with one row per plan and duration.

    Require a named tier, explicit duration, explicit market/currency header;
    reject duplicate durations, merged rows and ambiguous prices within a tier.
    """
    rows = table["rows"]
    if table.get("complex_rows") or table.get("nested"):
        return []
    header = [re.sub(r"\s+", " ", h.strip().casefold()) for h in rows[0]]
    tier_cols = [i for i,h in enumerate(header) if h in {"plan", "membership", "tier", "membership type"}]
    term_cols = [i for i,h in enumerate(header) if h in {"term", "duration", "billing period"}]
    price_cols = [i for i,h in enumerate(header) if h in {"us price", "u.s. price", "united states price", "price (us)", "price (u.s.)", "price (united states)"}]
    if not (len(tier_cols) == len(term_cols) == len(price_cols) == 1):
        return []
    ti, di, pi = tier_cols[0], term_cols[0], price_cols[0]
    grouped, invalid = {}, set()
    for row in rows[1:]:
        if len(row) != len(header):
            return []
        tier = row[ti].strip()
        if not tier:
            return []
        term = TERM.fullmatch(row[di].strip())
        price = US_PRICE.fullmatch(row[pi].strip())
        if not term or term[2] or not price:
            invalid.add(tier)
            continue
        months = int(term[1])
        cents = int(price[1])*100+int(price[2] or "0")
        if not 1 <= months <= 24 or cents <= 0:
            invalid.add(tier)
            continue
        plans = grouped.setdefault(tier, [])
        if any(p["months"] == months for p in plans):
            invalid.add(tier)
        plans.append({"months": months, "cents": cents, "source_label": row[di]})
    return [{"region": "United States", "tier": tier, "currency": "USD",
             "plans": sorted(plans, key=lambda p: p["months"])}
            for tier, plans in grouped.items() if tier not in invalid and len(plans) >= 2]
