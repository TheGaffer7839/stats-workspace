"""Extract literal, same-tier recurring subscription prices. Never convert currencies."""
import re
from decimal import Decimal

TERM = re.compile(r"^(\d{1,2})[\s-]*months?\s*(?:\(([^)]+)\))?$", re.I)
TERM_NAMES = {"monthly": 1, "quarterly": 3, "half-yearly": 6, "semiannual": 6, "semi-annual": 6, "annual": 12, "annually": 12, "yearly": 12, "1 year": 12}
REGIONS = {"US": ("United States", "USD"), "USA": ("United States", "USD"), "UNITED STATES": ("United States", "USD"), "INDIA": ("India", "INR"), "UK": ("United Kingdom", "GBP"), "UNITED KINGDOM": ("United Kingdom", "GBP")}
AMOUNT = r"(?:\d{1,7}|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?"
PRICE = re.compile(rf"^(?P<prefix>US\$|USD|\$|₹|INR|RS\.?|£|GBP)?\s*(?P<amount>{AMOUNT})\s*(?P<suffix>USD|INR|GBP)?(?:/-)?$", re.I)


def term(label):
    label = label.strip()
    match = TERM.fullmatch(label)
    if match:
        return int(match[1]), (match[2] or "").strip()
    name = TERM_NAMES.get(label.casefold())
    return (name, "") if name else (0, "")


def price_value(label, currency_hint=None, allow_ambiguous=False):
    match = PRICE.fullmatch(label.strip())
    if not match:
        return None
    prefix = (match["prefix"] or "").upper()
    suffix = (match["suffix"] or "").upper()
    currency = {"US$":"USD", "USD":"USD", "₹":"INR", "INR":"INR", "RS":"INR", "RS.":"INR", "£":"GBP", "GBP":"GBP"}.get(prefix)
    if prefix == "$":
        if suffix and suffix != "USD":
            return None
        if not suffix and not (allow_ambiguous and currency_hint == "USD"):
            return None
        currency = "USD"
    if currency and suffix and currency != suffix:
        return None
    currency = currency or suffix or (currency_hint if allow_ambiguous else None)
    if not currency or currency_hint and currency != currency_hint:
        return None
    cents = int(Decimal(match["amount"].replace(",", "")) * 100)
    return (currency, cents) if 0 < cents <= 100_000_000 else None


def build_plan(row, columns, labels, region, tier, currency_hint=None, allow_ambiguous=False):
    if len(columns) < 2 or len({m for _, m in columns}) != len(columns):
        return None
    plans, currencies = [], set()
    for i, months in columns:
        parsed = price_value(row[i], currency_hint, allow_ambiguous)
        if not parsed:
            return None
        currency, cents = parsed
        currencies.add(currency)
        plans.append({"months": months, "cents": cents, "source_label": labels[i]})
    if len(currencies) != 1:
        return None
    currency = currencies.pop()
    return {"region": region or "Market not stated", "tier": tier, "currency": currency, "plans": sorted(plans, key=lambda p:p["months"])}


def compare_plans(table):
    rows = table.get("rows", [])
    if table.get("nested") or len(rows) < 2 or not rows[0] or 0 in table.get("complex_rows", []):
        return []
    header = [h.strip().casefold() for h in rows[0]]
    if header[0] not in {"country", "region", "market", "plan", "membership", "tier", "membership type", "plan type", "subscription plan"}:
        return []
    regional = header[0] in {"country", "region", "market"}
    terms = {}
    for i, label in enumerate(rows[0][1:], 1):
        months, tier = term(label)
        if 1 <= months <= 24:
            terms.setdefault(tier or "Standard", []).append((i, months))
    if not terms:
        return compare_term_rows(table)
    result = []
    for ri, row in enumerate(rows[1:], 1):
        if ri in table.get("complex_rows", []) or len(row) != len(rows[0]) or not row[0].strip():
            continue
        for tier, columns in terms.items():
            # Tier-by-duration matrix: row gives tier, explicit currency in each cell.
            if not regional and tier != "Standard":
                continue
            region, hint = REGIONS.get(row[0].strip().upper(), (row[0], None)) if regional else (None, None)
            candidate = build_plan(row, columns, rows[0], region, tier if regional else row[0], hint)
            if candidate:
                result.append(candidate)
    return result


def compare_term_rows(table):
    """Require explicit market/currency header, named tier and exact duration."""
    rows = table["rows"]
    if table.get("complex_rows") or table.get("nested"):
        return []
    header = [re.sub(r"\s+", " ", h.strip().casefold()) for h in rows[0]]
    tier_cols = [i for i,h in enumerate(header) if h in {"plan", "membership", "tier", "membership type", "plan type", "subscription plan"}]
    term_cols = [i for i,h in enumerate(header) if h in {"term", "duration", "billing period"}]
    price_headers = {}
    for region, currency in set(REGIONS.values()):
        names = {region.casefold(), currency.casefold()}
        if currency == "USD": names |= {"us", "u.s."}
        if currency == "GBP": names |= {"uk", "u.k."}
        for name in names:
            for key in (f"{name} price", f"price ({name})", f"price in {name}"):
                price_headers[key] = (region, currency)
    price_cols = [i for i,h in enumerate(header) if h in price_headers]
    if not (len(tier_cols) == len(term_cols) == len(price_cols) == 1):
        return []
    ti, di, pi = tier_cols[0], term_cols[0], price_cols[0]
    region, currency = price_headers[header[pi]]
    grouped, invalid = {}, set()
    for row in rows[1:]:
        if len(row) != len(header) or not row[ti].strip():
            return []
        tier = row[ti].strip()
        months, qualifier = term(row[di])
        price = price_value(row[pi], currency, True)
        if qualifier or not 1 <= months <= 24 or not price:
            invalid.add(tier)
            continue
        plans = grouped.setdefault(tier, [])
        if any(p["months"] == months for p in plans):
            invalid.add(tier)
        plans.append({"months": months, "cents": price[1], "source_label": row[di]})
    return [{"region": region, "tier": tier, "currency": currency, "plans": sorted(plans,key=lambda p:p["months"])}
            for tier, plans in grouped.items() if tier not in invalid and len(plans)>=2]
