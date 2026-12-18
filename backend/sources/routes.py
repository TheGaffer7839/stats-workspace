"""Rules scoped to the measures supported by each live adapter."""

import re

from .intent import TRAVEL, sport_route
from .public_data import INDICATORS


def route(q, http=None):
    def has(pattern):
        return re.search(pattern, q, re.IGNORECASE)

    if has(
        r"\b(wikipedia|pageviews|possession|pass share|world cup|champions league|tickets?|salary|betting)\b"
    ):
        return
    if has(r"\bwikidata\b"):
        item = has(r"\bQ\d+\b")
        props = re.findall(r"\bP\d+\b", q.upper())
        if item and props:
            return "wikidata", {
                "entity": item[0].upper(),
                "properties": ",".join(props),
                "scope": "instances" if has(r"instances") else "entity",
            }
        return
    year = has(r"\b(?:19|20)\d\d\b")
    year = int(year[0]) if year else 0
    topics = re.sub("gross domestic product", "gdp", q, flags=re.IGNORECASE)
    if has(TRAVEL):
        if has("world bank") or (year and year <= 2020):
            return "world-bank", {"indicator": "ST.INT.ARVL", "year": year or 2020}
        return "tourist-arrivals", {"year": year}
    for code, (label, _) in sorted(
        INDICATORS.items(), key=lambda entry: -len(entry[1][0])
    ):
        if has(re.escape(code)) or re.search(
            r"\b" + re.escape(label) + r"\b", topics, re.IGNORECASE
        ):
            return "world-bank", {"indicator": code, "year": year}
    if has(
        r"\b(crypto(?:currenc(?:y|ies))?|digital assets?|coins?|tokens?|coingecko)\b"
    ) and not has("histor|last year"):
        return "crypto-markets", {}
    if has(r"open food facts|barcodes?|nutrition|sugars?"):
        codes = re.findall(r"\b\d{8,14}\b", q)
        if codes or has("open food facts"):
            return "food-facts", {"barcodes": ",".join(codes)} if codes else {}
    music = has(r"(?:albums? (?:by|from)|musicbrainz|discography of)\s+([\w .’'&-]+)")
    if music:
        return "musicbrainz", {"artist": music[1].strip(" .")}
    return sport_route(q, http)
