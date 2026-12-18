"""Find literal money mentions, never infer product identity or a final price."""
import re
from decimal import Decimal

# US-dollar sign is ambiguous until the shopper confirms market/currency.
# Preserve the exact token and context; do not normalize other currencies to USD.
MONEY = re.compile(r"(?<![\w$])(?P<token>(?:US\$|USD\s+|\$|₹|INR\s+|£|€)\s*(?P<amount>(?:\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d{2})?))(?!\d|[.,]\d)", re.I)
INR = re.compile(r"(?<![\w₹])(?P<token>(?:₹|INR\s+)\s*(?P<amount>\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d{2})?))(?!\d|[.,]\d)", re.I)


def money_mentions(text, limit=12):
    text = re.sub(r"\s+", " ", text[:200000]).strip()
    matches = sorted([*MONEY.finditer(text), *INR.finditer(text)], key=lambda m: m.start())
    out, seen = [], set()
    for match in matches:
        token = match["token"]
        cents = int(Decimal(match["amount"].replace(",", "")) * 100)
        if not 0 < cents <= 100_000_000:
            continue
        symbol = token.strip().upper()
        currency = "INR" if symbol.startswith(("₹", "INR")) else "GBP" if symbol.startswith("£") else "EUR" if symbol.startswith("€") else "USD" if symbol.startswith(("USD", "US$")) else "DOLLAR_UNSPECIFIED"
        # Quotes are literal mentions, including shipping, list prices or unrelated products.
        # The user explicitly chooses the product/market and amount.
        quote = text[max(0, match.start()-100):min(len(text),match.end()+100)]
        key = (match.start(), cents, currency)
        if key in seen:
            continue
        seen.add(key)
        out.append({"token": token, "cents": cents, "currency": currency, "context": quote})
        if len(out) >= limit:
            break
    return out


def product_price_mentions(text):
    """Exclude common recommendation sections and obvious shipping thresholds.

    Remaining amounts are still only literal mentions, not checked offers.
    """
    primary = re.split(r"(?im)^\s*#{1,6}\s+(?:you may also like|recommended products|related products|customers also bought|similar products|frequently bought together)\b", text[:200000], maxsplit=1)[0]
    quotes = money_mentions(primary)
    for q in quotes:
        before, _, after = q["context"].partition(q["token"])
        if re.search(r"(?:shipping charge|shipping on orders|orders|delivery fee)\s*(?:\*+)?\s*$", before, re.I) or re.match(r"\+", after):
            continue
        historical = bool(re.search(r"(?:price reduced from|was|regular price|list price|original price)\s*(?:[:*]\s*)?$", before, re.I))
        yield {**q, "historical": historical}
