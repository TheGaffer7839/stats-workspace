"""Rules scoped to the measures supported by each live adapter."""

import re

from .sports import EU, current


def route(q):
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
    if has(r"\b(tourism|tourists?|tourist arrivals|most visited countr\w*)\b"):
        if has("world bank"):
            year = has(r"\b(19|20)\d\d\b")
            return "world-bank", {
                "indicator": "ST.INT.ARVL",
                "year": int(year[0]) if year else 2020,
            }
        if has("countr|destination|most visited|tourist arrivals") and not has(
            r"\b20\d\d\b"
        ):
            return "tourist-arrivals", {}
    if has(r"\b(population|gdp|gross domestic product)\b"):
        year = has(r"\b(19|20)\d\d\b")
        return "world-bank", {
            "indicator": "SP.POP.TOTL"
            if has("population")
            else "NY.GDP.PCAP.CD"
            if has("per capita")
            else "NY.GDP.MKTP.CD",
            "year": int(year[0]) if year else 0,
        }
    if has(
        r"\b(crypto(?:currenc(?:y|ies))?|bitcoin|ethereum|btc|eth|coingecko)\b"
    ) and not has("histor|last year"):
        return "crypto-markets", {}
    if has(r"open food facts|barcodes?|nutrition|sugars?"):
        codes = re.findall(r"\b\d{8,14}\b", q)
        if codes or has("open food facts"):
            return "food-facts", {"barcodes": ",".join(codes)} if codes else {}
    music = has(r"(?:albums? (?:by|from)|musicbrainz|discography of)\s+([\w .’'&-]+)")
    if music:
        return "musicbrainz", {"artist": music[1].strip(" .")}
    league = next(
        (v for v in ["NBA", "MLB", "NHL", "NFL", *EU] if has(r"\b" + v + r"\b")), None
    )
    if has("premier league"):
        league = "EPL"
    pair = re.search(
        r"([A-Z][\w’'-]+ [A-Z][\w’'-]+) (?:been (?:worse|better) than|vs\.?|versus|and|or|compared to) ([A-Z][\w’'-]+ [A-Z][\w’'-]+)",
        q,
    )
    if has("LeBron James|Victor Wembanyama"):
        league = "NBA"
    if not league:
        return
    single = has(r"\b20\d\d\b")
    y = (
        int(single[0])
        if single
        else current(league) - int(bool(has(r"\b(?:last|previous|past) season\b")))
    )
    if not current(league) - 3 <= y <= current(league):
        return
    if league == "NBA" and (pair or has("LeBron James|Victor Wembanyama")):
        names = (
            list(pair.groups())
            if pair
            else [n for n in ("LeBron James", "Victor Wembanyama") if has(n)]
        )
        window = has(r"(?:last|past|previous)\s+(\d+|three)\s+seasons?")
        count = int(window[1].lower().replace("three", "3")) if window else 1
        if count > 3:
            return
        return "nba-players", {
            "players": ",".join(names),
            "seasons": count,
            "season": y
            - int(bool(window and not single and not has("including this"))),
        }
    if has(
        r"\b(player\w*|sacks|tackles|interceptions|scorers?|batting|home runs?|passing yards|rushing yards|skaters?|rebounds|assists)\b"
    ):
        if league in EU:
            return "football-players", {"league": league, "season": y}
        if league == "NFL" and has("defens|sacks|tackles|interceptions"):
            return "nfl-players", {"season": y, "unit": "defense"}
        return league.lower() + "-players", {"season": y}
    if has(
        r"\b(standings|records?|home|away|concedes?|conceded|table|wins?|losses|teams?|rankings?)\b"
    ) and not has(r"\b(results?|scores?)\b"):
        return "league-standings", {"league": league, "season": y}
    if has(r"\b(results?|scores?|games?|matches)\b"):
        team = has(
            r"\b(?:results?|scores?|games?|matches) for (?:the )?([\w. -]+?)(?: this | last | in | during |[?.,]|$)"
        )
        params = {"league": league, "season": y}
        if team:
            params["team"] = team[1].strip()
        return "team-results", params
